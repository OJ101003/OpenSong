"""The SMEP channel and the MDE (Multi Device Experience) sub-protocol.

SMEP frames use the normal envelope with ``FC``/``CC`` markers and msg id
``0x01``. The real opcode is ``payload[0]``:

* ``READ_PROPERTY``  (0x44): ``key (u16 LE)``
* ``WRITE_PROPERTY`` (0x43): ``key (u16 LE) | len (u8) | value``
* ``NOTIFY_PROPERTY``(0x45): one or more ``key | len | value`` records

Auto Switch rides on property ``0x0304`` (host -> buds) and ``0x0502``
(buds -> host). The value of an MDE write is ``00 00 | opcode | args``.
For opcode ``0x0B`` (MDE_VERSION) the argument is the host's ``asVer``.

The buds keep a RAM record per connected peer. When a second audio link comes
up, a peer whose ``asVer`` is not 2 or 3 is released with reason ``0xA9``.
Writing ``asVer=2`` makes this host look like an Auto Switch capable Galaxy
device, so the buds keep both links (multipoint). The record is cleared when
the buds go back in the case, so the write must be repeated on every connect.
"""

from __future__ import annotations

from dataclasses import dataclass

from .frame import Channel, Frame
from .ids import MdeOp, MsgId, SmepOp, SmepProperty


@dataclass
class Property:
    key: int
    value: bytes

    @property
    def name(self) -> str:
        try:
            return SmepProperty(self.key).name
        except ValueError:
            return f"0x{self.key:04X}"


def smep_frame(op: SmepOp, body: bytes = b"") -> Frame:
    return Frame(MsgId.SMEP_ENVELOPE, bytes([op]) + body, channel=Channel.SMEP)


def read_property(key: int) -> Frame:
    return smep_frame(SmepOp.READ_PROPERTY, key.to_bytes(2, "little"))


def write_property(key: int, value: bytes) -> Frame:
    if len(value) > 0xFF:
        raise ValueError("property value too long")
    return smep_frame(SmepOp.WRITE_PROPERTY, key.to_bytes(2, "little") + bytes([len(value)]) + value)


def mde_command(op: MdeOp, args: bytes) -> Frame:
    return write_property(SmepProperty.CMD_MDE, b"\x00\x00" + bytes([op]) + args)


def mde_set_as_version(as_ver: int = 2) -> Frame:
    """The frame a Galaxy phone sends to declare Auto Switch support.

    ``asVer=2`` encodes to ``FC 0B 00 01 43 04 03 04 00 00 0B 02 1E AF CC``.
    """
    return mde_command(MdeOp.VERSION, bytes([as_ver]))


def decode_properties(data: bytes) -> list[Property]:
    """Decode ``key | len | value`` records.

    Some firmware declares a length larger than what is left (notably
    DESCRIPTION_EIR_MANU_DATA), so the value is clamped to the remaining bytes.
    """
    props = []
    i = 0
    while i + 3 <= len(data):
        key = int.from_bytes(data[i : i + 2], "little")
        length = min(data[i + 2], len(data) - i - 3)
        props.append(Property(key, bytes(data[i + 3 : i + 3 + length])))
        i += 3 + length
    return props


@dataclass
class SmepMessage:
    op: int
    body: bytes

    @classmethod
    def from_frame(cls, frame: Frame) -> "SmepMessage":
        if frame.msg_id != MsgId.SMEP_ENVELOPE or not frame.payload:
            raise ValueError("not an SMEP frame")
        return cls(frame.payload[0], frame.payload[1:])

    @property
    def op_name(self) -> str:
        try:
            return SmepOp(self.op).name
        except ValueError:
            return f"0x{self.op:02X}"

    def properties(self) -> list[Property]:
        """Decode ``key | len | value`` records.

        WRITE requests and NOTIFYs always carry records. A READ *request* is
        just a 2-byte key. The buds answer with the same opcode: a single-key
        read returns one record, while a group read (key ``0xNN00``) echoes
        the bare group key and then lists every record in the group.
        """
        if self.op in (SmepOp.NOTIFY_PROPERTY, SmepOp.WRITE_PROPERTY):
            return decode_properties(self.body)
        if self.op == SmepOp.READ_PROPERTY and len(self.body) > 2:
            body = self.body[2:] if self.body[0] == 0x00 else self.body
            return decode_properties(body)
        return []


def as_version_from_report(msg: SmepMessage) -> int | None:
    """Pull asVer out of an MDE report (``NOTIFY 02 05 <len> 0B ...``)."""
    if msg.op != SmepOp.NOTIFY_PROPERTY:
        return None
    for prop in msg.properties():
        if prop.key == SmepProperty.REPORT_MDE and len(prop.value) >= 4 and prop.value[0] == MdeOp.VERSION:
            return prop.value[3]
    return None


@dataclass
class MdePeer:
    """One connected host as the buds see it (30-byte record).

    Layout observed on Buds3 Pro; fields after ``flags`` are not decoded yet::

        0-3   ff ff ff ff   account hash? (unset on every host seen so far)
        4-5   address suffix, last two bytes of the host's BD_ADDR
        6     slot
        7     asVer
        8     flags (bit 0 differs between hosts: requester or audio owner?)
    """

    raw: bytes

    @property
    def account_hash(self) -> bytes:
        return self.raw[0:4]

    @property
    def address_suffix(self) -> str:
        return f"{self.raw[4]:02X}:{self.raw[5]:02X}"

    @property
    def slot(self) -> int:
        return self.raw[6]

    @property
    def as_ver(self) -> int:
        return self.raw[7]

    @property
    def flags(self) -> int:
        return self.raw[8]

    def matches(self, address: str) -> bool:
        from ..bt import normalize_address

        try:
            return normalize_address(address).endswith(self.address_suffix)
        except ValueError:
            return False


@dataclass
class MdeReport:
    """Decoded REPORT_MDE (``0x0502``) value.

    Pushed after an MDE_VERSION write. Reports also turn up unsolicited, most
    likely when *another* host writes MDE_VERSION. They can't be requested
    (a 60 s passive capture with no MDE writes saw none).

    Header (11 bytes)::

        0     0x0B  MDE_VERSION opcode
        1-2   ??    byte 2 varies between pushes (0x80, 0x81, 0x85, 0x87: event code?)
        3     asVer of the host the report answers
        4-7   ??    byte 7 varies too (0x00, 0x01, 0x80)
        8     ??
        9-10  record size, u16 LE (0x1E = 30)

    then one ``MdePeer`` record per connected host, then a few trailing bytes.
    """

    raw: bytes
    as_ver: int
    peers: list[MdePeer]

    HEADER = 11

    @classmethod
    def decode(cls, value: bytes) -> "MdeReport":
        if len(value) < cls.HEADER or value[0] != MdeOp.VERSION:
            raise ValueError("not an MDE_VERSION report")
        size = int.from_bytes(value[9:11], "little")
        if size < 9:
            raise ValueError(f"implausible MDE record size {size}")
        peers = []
        i = cls.HEADER
        while i + size <= len(value):
            record = value[i : i + size]
            if record[0:4] != b"\xff\xff\xff\xff" and not any(record[4:9]):
                break
            peers.append(MdePeer(bytes(record)))
            i += size
        return cls(bytes(value), value[3], peers)


def mde_report_from(msg: SmepMessage) -> MdeReport | None:
    """The MDE report in a NOTIFY, or None. Malformed reports are ignored, not raised."""
    if msg.op != SmepOp.NOTIFY_PROPERTY:
        return None
    for prop in msg.properties():
        if prop.key == SmepProperty.REPORT_MDE and prop.value[:1] == bytes([MdeOp.VERSION]):
            try:
                return MdeReport.decode(prop.value)
            except ValueError:
                return None
    return None


def report_in_frame(frame: Frame) -> MdeReport | None:
    """Like ``mde_report_from`` but takes a raw frame; never raises."""
    try:
        return mde_report_from(SmepMessage.from_frame(frame))
    except ValueError:
        return None
