"""Authenticated UDP multicast between OpenSong agents on one LAN.

Each datagram is ``{"m": <message>, "t": <unix time>, "h": <hmac>}`` where the
HMAC-SHA256 covers ``m`` and ``t`` with the group's shared key. Datagrams more
than ``MAX_SKEW`` seconds old, or replays of a seen ``(host, seq, t)``, are
dropped.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import socket
import struct
import time
from collections import deque

from .coordinator import Message

log = logging.getLogger(__name__)

GROUP = "239.255.42.99"
PORT = 47999
MAX_SKEW = 10.0


def new_key() -> str:
    return secrets.token_hex(32)


def seal(message: Message, key: bytes, now: float | None = None) -> bytes:
    body = {"m": message.to_dict(), "t": round(now if now is not None else time.time(), 3)}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    body["h"] = hmac.new(key, canonical, hashlib.sha256).hexdigest()
    return json.dumps(body, separators=(",", ":")).encode()


class Opener:
    def __init__(self, key: bytes, max_skew: float = MAX_SKEW):
        self.key = key
        self.max_skew = max_skew
        self._seen: deque[tuple] = deque(maxlen=512)

    def open(self, data: bytes, now: float | None = None) -> Message | None:
        """Verify and decode a datagram. Anything malformed, forged or stale is None.

        Datagrams come from anyone on the LAN, so nothing about their shape is
        trusted until the HMAC checks out, and even then decoding must not raise.
        """
        try:
            body = json.loads(data)
        except (ValueError, UnicodeDecodeError, RecursionError):
            return None
        if not isinstance(body, dict):
            return None
        mac = body.pop("h", None)
        if not isinstance(mac, str):
            return None
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        if not hmac.compare_digest(mac.encode(), hmac.new(self.key, canonical, hashlib.sha256).hexdigest().encode()):
            return None
        try:
            sent = float(body["t"])
            msg = Message.from_dict(body["m"])
        except (KeyError, TypeError, ValueError, AttributeError):
            return None
        now = now if now is not None else time.time()
        if abs(now - sent) > self.max_skew:
            return None
        tag = (msg.host, msg.seq, sent)
        if tag in self._seen:
            return None
        self._seen.append(tag)
        return msg


class Multicast:
    def __init__(self, key: bytes, group: str = GROUP, port: int = PORT):
        self.key = key
        self.group = group
        self.port = port
        self.opener = Opener(key)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("", port))
        mreq = struct.pack("4sl", socket.inet_aton(group), socket.INADDR_ANY)
        self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        self.sock.setblocking(False)

    def send(self, message: Message) -> None:
        self.sock.sendto(seal(message, self.key), (self.group, self.port))

    def receive(self) -> list[Message]:
        out = []
        while True:
            try:
                data, _ = self.sock.recvfrom(4096)
            except (BlockingIOError, InterruptedError):
                return out
            except OSError as e:
                log.debug("multicast recv: %s", e)
                return out
            msg = self.opener.open(data)
            if msg is not None:
                out.append(msg)

    def close(self) -> None:
        self.sock.close()
