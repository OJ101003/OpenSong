"""Windows Bluetooth backend (WinRT via pywinrt)."""

from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from .. import sdp
from . import PairedDevice, normalize_address

log = logging.getLogger(__name__)


def _addr_to_int(address: str) -> int:
    return int(normalize_address(address).replace(":", ""), 16)


def _int_to_addr(value: int) -> str:
    return normalize_address(f"{value:012X}")


def _buffer_bytes(buf) -> bytes:
    try:
        return bytes(memoryview(buf))
    except TypeError:
        from winrt.windows.storage.streams import DataReader

        reader = DataReader.from_buffer(buf)
        out = bytearray(buf.length)
        reader.read_bytes(out)
        return bytes(out)


class WindowsResolver:
    def paired_devices(self) -> list[PairedDevice]:
        return asyncio.run(self._paired_devices())

    def local_address(self) -> str:
        """Address of this PC's default Bluetooth adapter."""
        from winrt.windows.devices.bluetooth import BluetoothAdapter

        async def get():
            return (await BluetoothAdapter.get_default_async()).bluetooth_address

        return _int_to_addr(asyncio.run(get()))

    def rfcomm_channel(self, address: str, service: UUID) -> int | None:
        return asyncio.run(self._rfcomm_channel(address, service))

    def rfcomm_services(self, address: str) -> dict[UUID, int | None]:
        """Every RFCOMM service the device advertises, with its channel."""
        return asyncio.run(self._rfcomm_services(address))

    async def _paired_devices(self) -> list[PairedDevice]:
        from winrt.windows.devices.bluetooth import BluetoothConnectionStatus, BluetoothDevice
        from winrt.windows.devices.enumeration import DeviceInformation

        selector = BluetoothDevice.get_device_selector_from_pairing_state(True)
        infos = await DeviceInformation.find_all_async_aqs_filter(selector)
        devices = []
        for info in infos:
            dev = await BluetoothDevice.from_id_async(info.id)
            if dev is None:
                continue
            devices.append(PairedDevice(
                name=dev.name,
                address=_int_to_addr(dev.bluetooth_address),
                connected=dev.connection_status == BluetoothConnectionStatus.CONNECTED,
            ))
        return devices

    async def _device(self, address: str):
        from winrt.windows.devices.bluetooth import BluetoothDevice

        dev = await BluetoothDevice.from_bluetooth_address_async(_addr_to_int(address))
        if dev is None:
            raise LookupError(f"{address} is not a known Bluetooth device (pair it first)")
        return dev

    async def _channel_of(self, svc, mode=None) -> int | None:
        from winrt.windows.devices.bluetooth import BluetoothCacheMode

        attrs = await svc.get_sdp_raw_attributes_with_cache_mode_async(
            BluetoothCacheMode.UNCACHED if mode is None else mode)
        if sdp.ATTR_PROTOCOL_DESCRIPTOR_LIST not in attrs:
            return None
        return sdp.rfcomm_channel(_buffer_bytes(attrs[sdp.ATTR_PROTOCOL_DESCRIPTOR_LIST]))

    async def _rfcomm_channel(self, address: str, service: UUID) -> int | None:
        from winrt.windows.devices.bluetooth import BluetoothCacheMode
        from winrt.windows.devices.bluetooth.rfcomm import RfcommServiceId

        dev = await self._device(address)
        # A live (uncached) SDP query returns "success, no services" when the
        # device isn't reachable at that moment, so fall back to Windows' cache.
        for mode in (BluetoothCacheMode.UNCACHED, BluetoothCacheMode.CACHED):
            result = await dev.get_rfcomm_services_for_id_with_cache_mode_async(
                RfcommServiceId.from_uuid(service), mode)
            services = list(result.services)
            if services:
                return await self._channel_of(services[0], mode)
            log.debug("%s: no %s in %s SDP (error %s)", address, service, mode, result.error)
        return None

    async def _rfcomm_services(self, address: str) -> dict[UUID, int | None]:
        from winrt.windows.devices.bluetooth import BluetoothCacheMode

        dev = await self._device(address)
        result = await dev.get_rfcomm_services_with_cache_mode_async(BluetoothCacheMode.UNCACHED)
        found = {}
        for svc in result.services:
            found[svc.service_id.uuid] = await self._channel_of(svc)
        return found
