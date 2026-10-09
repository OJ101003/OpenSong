"""Manager-channel messages that matter for switching."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntFlag

from .frame import Frame
from .ids import ClientDeviceType, MsgId


def manager_info(client: ClientDeviceType = ClientDeviceType.SAMSUNG, android_sdk: int = 34) -> Frame:
    """Sent by the Galaxy Wearable app after the buds' first status push."""
    return Frame(MsgId.MANAGER_INFO, bytes([1, client, android_sdk]))


def set_seamless_connection(enabled: bool) -> Frame:
    # The firmware stores the inverse ("disable seamless") flag.
    return Frame(MsgId.SET_SEAMLESS_CONNECTION, bytes([0 if enabled else 1]))


def dump_bonded_devices() -> Frame:
    return Frame(MsgId.DUMP_BONDED_DEVICES)


class StreamingMask(IntFlag):
    A2DP_MUSIC = 1
    HFP_CALL = 2
    CIS_MUSIC = 4
    BIS = 8
    CIS_CALL = 16


@dataclass
class MultipointInfo:
    revision: int
    supported: bool
    one_device: bool
    background_focus: bool
    streaming: StreamingMask

    @classmethod
    def decode(cls, payload: bytes) -> "MultipointInfo":
        if len(payload) < 5:
            raise ValueError("MULTIPOINT_INFO payload too short")
        return cls(
            revision=payload[0],
            supported=payload[1] == 1,
            one_device=payload[2] == 1,
            background_focus=payload[3] == 1,
            streaming=StreamingMask(payload[4] & 0x1F),
        )
