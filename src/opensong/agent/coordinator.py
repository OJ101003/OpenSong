"""Hand-off negotiation between hosts, modelled on Samsung Auto Switch.

Samsung hosts agree on who owns the earbuds through the account cloud and
BLE. We replace that with a small LAN protocol between OpenSong agents:

    CLAIM(device, priority)   "I just started a call/media and want the buds"
    YIELD(device, to)         "I released them, go ahead and connect"
    DENY(device, to)          "I'm busy with something at least as important"

Policy (same as Samsung's):
* a call takes the buds from a host that is only playing media or idle;
* media takes them from an idle host;
* nothing takes them from a host doing something of equal or higher priority.

If nobody answers a claim within ``claim_timeout``, the buds are either free
or held by a host without an agent (e.g. an iPhone), so we just connect.

This module is pure logic: inputs are events, outputs are ``Action`` lists,
and time is injected, so it can be tested without radios or sockets.
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from enum import Enum

from ..activity import Activity


class Kind(str, Enum):
    CLAIM = "claim"
    YIELD = "yield"
    DENY = "deny"


@dataclass(frozen=True)
class Message:
    kind: Kind
    host: str
    device: str
    priority: int = 0
    to: str | None = None
    seq: int = 0

    def to_dict(self) -> dict:
        return {"kind": self.kind.value, "host": self.host, "device": self.device,
                "priority": self.priority, "to": self.to, "seq": self.seq}

    @classmethod
    def from_dict(cls, d: dict) -> "Message":
        return cls(Kind(d["kind"]), str(d["host"]), str(d["device"]).upper(),
                   int(d.get("priority", 0)), d.get("to"), int(d.get("seq", 0)))


@dataclass(frozen=True)
class Send:
    message: Message


@dataclass(frozen=True)
class Connect:
    device: str


@dataclass(frozen=True)
class Disconnect:
    device: str


@dataclass(frozen=True)
class Notify:
    text: str


Action = Send | Connect | Disconnect | Notify


@dataclass
class _Pending:
    priority: int
    deadline: float


@dataclass
class Coordinator:
    host: str
    devices: list[str]
    claim_timeout: float = 2.0
    clock: callable = time.monotonic
    activity: Activity = Activity.IDLE
    connected: dict[str, bool] = field(default_factory=dict)
    _pending: dict[str, _Pending] = field(default_factory=dict)
    _seq: itertools.count = field(default_factory=lambda: itertools.count(1))

    def __post_init__(self):
        self.devices = [d.upper() for d in self.devices]
        for d in self.devices:
            self.connected.setdefault(d, False)

    def _msg(self, kind: Kind, device: str, to: str | None = None) -> Send:
        return Send(Message(kind, self.host, device, int(self.activity), to, next(self._seq)))

    # Local events

    def on_activity(self, activity: Activity) -> list[Action]:
        """Call whenever the local activity is sampled."""
        previous, self.activity = self.activity, activity
        if activity <= previous:
            return []
        actions: list[Action] = []
        for device in self.devices:
            if self.connected[device] or device in self._pending:
                continue
            self._pending[device] = _Pending(int(activity), self.clock() + self.claim_timeout)
            actions.append(self._msg(Kind.CLAIM, device))
        return actions

    def on_connection(self, device: str, connected: bool) -> list[Action]:
        """Call when the local Bluetooth stack reports a link change."""
        device = device.upper()
        if device in self.connected:
            self.connected[device] = connected
            if connected:
                self._pending.pop(device, None)
        return []

    def tick(self) -> list[Action]:
        """Call periodically; resolves claims nobody answered."""
        now = self.clock()
        actions: list[Action] = []
        for device, pending in list(self._pending.items()):
            if now >= pending.deadline:
                del self._pending[device]
                if self.activity >= pending.priority:
                    actions.append(Connect(device))
        return actions

    # Remote events

    def on_message(self, msg: Message) -> list[Action]:
        if msg.host == self.host or msg.device not in self.connected:
            return []
        if msg.kind is Kind.CLAIM:
            return self._on_claim(msg)
        if msg.to != self.host:
            return []
        if msg.kind is Kind.YIELD and self._pending.pop(msg.device, None):
            return [Connect(msg.device)]
        if msg.kind is Kind.DENY and self._pending.pop(msg.device, None):
            return [Notify(f"{msg.host} kept {msg.device} (busy with {Activity(msg.priority).name.lower()})")]
        return []

    def _on_claim(self, msg: Message) -> list[Action]:
        device = msg.device
        if not self.connected[device]:
            return []
        if int(self.activity) >= msg.priority:
            return [self._msg(Kind.DENY, device, to=msg.host)]
        self.connected[device] = False
        return [
            Disconnect(device),
            self._msg(Kind.YIELD, device, to=msg.host),
            Notify(f"{device} moved to {msg.host}"),
        ]
