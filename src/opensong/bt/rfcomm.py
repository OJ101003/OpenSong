"""Blocking RFCOMM link that speaks Galaxy Buds frames.

Uses the standard library socket, which supports RFCOMM on Windows
(Winsock AF_BTH) and Linux (BlueZ). The channel number comes from SDP.
"""

from __future__ import annotations

import logging
import socket
import time

from ..protocol.frame import Channel, Frame, FrameReader

log = logging.getLogger(__name__)


class RfcommLink:
    def __init__(self, address: str, rfcomm_channel: int, framing: Channel):
        self.address = address
        self.rfcomm_channel = rfcomm_channel
        self.framing = framing
        self._sock: socket.socket | None = None
        self._reader = FrameReader(framing)

    def connect(self, timeout: float = 10.0) -> None:
        sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
        sock.settimeout(timeout)
        sock.connect((self.address, self.rfcomm_channel))
        self._sock = sock
        log.info("connected to %s ch %d (%s)", self.address, self.rfcomm_channel, self.framing.name)

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None

    def __enter__(self) -> "RfcommLink":
        if self._sock is None:
            self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def send(self, frame: Frame) -> None:
        if self._sock is None:
            raise ConnectionError("not connected")
        if frame.channel is not self.framing:
            raise ValueError(f"{frame.channel.name} frame on a {self.framing.name} link")
        data = frame.encode()
        log.debug(">> %s", data.hex(" "))
        self._sock.sendall(data)

    def read_frames(self, duration: float) -> list[Frame]:
        """Collect every frame that arrives within ``duration`` seconds."""
        if self._sock is None:
            raise ConnectionError("not connected")
        frames: list[Frame] = []
        deadline = time.monotonic() + duration
        while (remaining := deadline - time.monotonic()) > 0:
            self._sock.settimeout(remaining)
            try:
                data = self._sock.recv(4096)
            except socket.timeout:
                break
            if not data:
                raise ConnectionError("remote closed the link")
            log.debug("<< %s", data.hex(" "))
            frames.extend(self._reader.feed(data))
        for err in self._reader.errors:
            log.warning("dropped bytes: %s", err)
        self._reader.errors.clear()
        return frames


def connect_with_retry(address: str, rfcomm_channel: int, framing: Channel,
                       attempts: int = 4, delay: float = 1.5) -> RfcommLink:
    """The buds' SMEP server often refuses the first attempts, so retry."""
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        link = RfcommLink(address, rfcomm_channel, framing)
        try:
            link.connect()
            return link
        except OSError as e:
            last = e
            log.warning("connect attempt %d/%d failed: %s", attempt, attempts, e)
            link.close()
            if attempt < attempts:
                time.sleep(delay)
    raise ConnectionError(f"could not open RFCOMM ch {rfcomm_channel} on {address}") from last
