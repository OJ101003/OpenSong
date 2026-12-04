"""Connect and disconnect Bluetooth audio on Windows.

Windows has no public "connect this headset" API. The Bluetooth audio driver
does implement ``KSPROPSETID_BtAudio`` with ``KSPROPERTY_ONESHOT_RECONNECT``
and ``KSPROPERTY_ONESHOT_DISCONNECT``, the same calls the Settings app makes.
We reach the driver's KS filter through Core Audio:

    IMMDevice (endpoint) -> IDeviceTopology -> IConnector[0]
        -> GetDeviceIdConnectedTo()   e.g. bthenum#{0000110b-...}_..._<bdaddr>_c00000000
    IMMDeviceEnumerator.GetDevice(filter id) -> Activate(IKsControl) -> KsProperty()

ToothTray (github.com/m2jean/ToothTray) uses the same driver properties.
The A2DP filter id contains the headset's address, which is how endpoints are
matched to Bluetooth devices.
"""

from __future__ import annotations

import ctypes
import logging
import re
import threading
import time
from ctypes import HRESULT, POINTER, Structure, byref, c_void_p, c_wchar_p
from ctypes.wintypes import BOOL, DWORD, UINT, ULONG
from dataclasses import dataclass

import comtypes
from comtypes import COMMETHOD, GUID, IUnknown

from ..bt import normalize_address

log = logging.getLogger(__name__)

CLSCTX_ALL = 23
E_RENDER, E_CAPTURE, E_ALL = 0, 1, 2
DEVICE_STATE_ACTIVE = 0x1
DEVICE_STATE_NOTPRESENT = 0x4
DEVICE_STATE_UNPLUGGED = 0x8
# A disconnected Bluetooth headset's endpoint is UNPLUGGED at first, but
# Windows soon marks it NOTPRESENT (shown as "absent" by ToothTray). Its KS
# filter still takes ONESHOT_RECONNECT, so both states must be enumerated.
# DISABLED endpoints are left out: the user turned those off in Sound settings.
_STATE_MASK = DEVICE_STATE_ACTIVE | DEVICE_STATE_UNPLUGGED | DEVICE_STATE_NOTPRESENT
_STATE_NAMES = {DEVICE_STATE_ACTIVE: "active", DEVICE_STATE_NOTPRESENT: "absent", DEVICE_STATE_UNPLUGGED: "disconnected"}
STGM_READ = 0

KSPROPSETID_BtAudio = GUID("{7FA06C40-B8F6-4C7E-8556-E8C33A12E54D}")
KSPROPERTY_ONESHOT_RECONNECT = 0
KSPROPERTY_ONESHOT_DISCONNECT = 1
KSPROPERTY_TYPE_GET = 0x1

CLSID_MMDeviceEnumerator = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")


class PROPERTYKEY(Structure):
    _fields_ = [("fmtid", GUID), ("pid", DWORD)]


PKEY_Device_FriendlyName = PROPERTYKEY(GUID("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 14)
PKEY_Device_ContainerId = PROPERTYKEY(GUID("{8C7ED206-3F8A-4827-B3AB-AE9E1FAEFC6C}"), 2)
VT_LPWSTR = 31
VT_CLSID = 72


class PROPVARIANT(Structure):
    # Only pointer-valued variants (VT_LPWSTR, VT_CLSID) are read here.
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                ("r3", ctypes.c_ushort), ("ptr", c_void_p), ("pad", c_void_p)]


_ole32 = ctypes.WinDLL("ole32")
_ole32.CoTaskMemFree.argtypes = [c_void_p]
_ole32.CoTaskMemFree.restype = None
_ole32.PropVariantClear.argtypes = [POINTER(PROPVARIANT)]
_ole32.PropVariantClear.restype = HRESULT


def _take_string(ptr) -> str:
    """Copy a CoTaskMem-allocated wide string and free it."""
    if not ptr:
        return ""
    try:
        return ctypes.wstring_at(ptr)
    finally:
        _ole32.CoTaskMemFree(ptr)


class KSPROPERTY(Structure):
    _fields_ = [("Set", GUID), ("Id", ULONG), ("Flags", ULONG)]


class IPropertyStore(IUnknown):
    _iid_ = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(DWORD))),
        COMMETHOD([], HRESULT, "GetAt", (["in"], DWORD), (["out"], POINTER(PROPERTYKEY))),
        COMMETHOD([], HRESULT, "GetValue", (["in"], POINTER(PROPERTYKEY)), (["out"], POINTER(PROPVARIANT))),
    ]


class IKsControl(IUnknown):
    _iid_ = GUID("{28F54685-06FD-11D2-B27A-00A0C9223196}")
    _methods_ = [
        COMMETHOD([], HRESULT, "KsProperty",
                  (["in"], POINTER(KSPROPERTY)), (["in"], ULONG),
                  (["in"], c_void_p), (["in"], ULONG), (["out"], POINTER(ULONG))),
    ]


class IConnector(IUnknown):
    _iid_ = GUID("{9C2C4058-23F5-41DE-877A-DF3AF236A09E}")


IConnector._methods_ = [
    COMMETHOD([], HRESULT, "GetType", (["out"], POINTER(UINT))),
    COMMETHOD([], HRESULT, "GetDataFlow", (["out"], POINTER(UINT))),
    COMMETHOD([], HRESULT, "ConnectTo", (["in"], POINTER(IConnector))),
    COMMETHOD([], HRESULT, "Disconnect"),
    COMMETHOD([], HRESULT, "IsConnected", (["out"], POINTER(BOOL))),
    COMMETHOD([], HRESULT, "GetConnectedTo", (["out"], POINTER(POINTER(IConnector)))),
    COMMETHOD([], HRESULT, "GetConnectorIdConnectedTo", (["out"], POINTER(c_void_p))),
    COMMETHOD([], HRESULT, "GetDeviceIdConnectedTo", (["out"], POINTER(c_void_p))),
]


class IDeviceTopology(IUnknown):
    _iid_ = GUID("{2A07407E-6497-4A18-9787-32F79BD0D98F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetConnectorCount", (["out"], POINTER(UINT))),
        COMMETHOD([], HRESULT, "GetConnector", (["in"], UINT), (["out"], POINTER(POINTER(IConnector)))),
    ]


class IMMDevice(IUnknown):
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID)), (["in"], DWORD),
                  (["in"], c_void_p), (["out"], POINTER(POINTER(IUnknown)))),
        COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], DWORD), (["out"], POINTER(POINTER(IPropertyStore)))),
        COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(DWORD))),
    ]


class IMMDeviceCollection(IUnknown):
    _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(UINT))),
        COMMETHOD([], HRESULT, "Item", (["in"], UINT), (["out"], POINTER(POINTER(IMMDevice)))),
    ]


class IMMDeviceEnumerator(IUnknown):
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = [
        COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], UINT), (["in"], DWORD),
                  (["out"], POINTER(POINTER(IMMDeviceCollection)))),
        COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], UINT), (["in"], UINT),
                  (["out"], POINTER(POINTER(IMMDevice)))),
        COMMETHOD([], HRESULT, "GetDevice", (["in"], c_wchar_p), (["out"], POINTER(POINTER(IMMDevice)))),
    ]


_BT_ADDR = re.compile(r"[&_#]([0-9a-f]{12})(?:_|&|#|$)", re.IGNORECASE)


@dataclass
class BtAudioEndpoint:
    name: str
    endpoint_id: str
    filter_id: str
    address: str | None
    active: bool
    flow: str
    container: str | None = None
    profile: str = "a2dp"   # "a2dp" or "hfp"
    state: str = ""         # "active", "disconnected" or "absent"

    def _ks(self) -> IKsControl:
        return _ks_control(self.filter_id)

    def connect(self) -> None:
        _oneshot(self._ks(), KSPROPERTY_ONESHOT_RECONNECT)

    def disconnect(self) -> None:
        _oneshot(self._ks(), KSPROPERTY_ONESHOT_DISCONNECT)


_local = threading.local()


def _enumerator() -> IMMDeviceEnumerator:
    """One COM init and one enumerator per thread, reused across calls."""
    enum = getattr(_local, "enumerator", None)
    if enum is None:
        comtypes.CoInitialize()
        enum = comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, CLSCTX_ALL)
        _local.enumerator = enum
    return enum


def _endpoint_connector(device: IMMDevice) -> IConnector:
    topo = device.Activate(byref(IDeviceTopology._iid_), CLSCTX_ALL, None).QueryInterface(IDeviceTopology)
    return topo.GetConnector(0)


def _ks_control(filter_id: str) -> IKsControl:
    """Open the Bluetooth driver's KS filter (the device the endpoint connects to)."""
    filter_device = _enumerator().GetDevice(filter_id)
    return filter_device.Activate(byref(IKsControl._iid_), CLSCTX_ALL, None).QueryInterface(IKsControl)


def _oneshot(ks: IKsControl, prop_id: int) -> None:
    prop = KSPROPERTY(KSPROPSETID_BtAudio, prop_id, KSPROPERTY_TYPE_GET)
    ks.KsProperty(byref(prop), ctypes.sizeof(prop), None, 0)


def _iter_devices(flow: int, state_mask: int):
    coll = _enumerator().EnumAudioEndpoints(flow, state_mask)
    for i in range(coll.GetCount()):
        yield coll.Item(i)


def _property(store: IPropertyStore, key: PROPERTYKEY) -> str | None:
    """Read a VT_LPWSTR or VT_CLSID property as a string, freeing the PROPVARIANT."""
    try:
        value = store.GetValue(byref(key))
    except comtypes.COMError:
        return None
    try:
        if value.vt == VT_LPWSTR and value.ptr:
            return ctypes.wstring_at(value.ptr)
        if value.vt == VT_CLSID and value.ptr:
            return str(GUID.from_address(value.ptr)).lower()
        return None
    finally:
        _ole32.PropVariantClear(byref(value))


def bluetooth_endpoints() -> list[BtAudioEndpoint]:
    """Every render/capture endpoint that is backed by a Bluetooth audio driver.

    Only A2DP filter ids carry the headset's address. Hands-free (HFP)
    endpoints get it through the container id they share with the A2DP one.
    """
    found = []
    for flow, flow_name in ((E_RENDER, "render"), (E_CAPTURE, "capture")):
        for dev in _iter_devices(flow, _STATE_MASK):
            try:
                filter_id = _take_string(_endpoint_connector(dev).GetDeviceIdConnectedTo())
                if "bth" not in filter_id.lower():
                    continue
                store = dev.OpenPropertyStore(STGM_READ)
                match = _BT_ADDR.search(filter_id)
                state = dev.GetState()
                found.append(BtAudioEndpoint(
                    name=_property(store, PKEY_Device_FriendlyName) or "",
                    endpoint_id=_take_string(dev.GetId()),
                    filter_id=filter_id,
                    address=normalize_address(match.group(1)) if match else None,
                    active=state == DEVICE_STATE_ACTIVE,
                    flow=flow_name,
                    container=_property(store, PKEY_Device_ContainerId),
                    profile="hfp" if "bthhfenum" in filter_id.lower() else "a2dp",
                    state=_STATE_NAMES.get(state, f"0x{state:x}"),
                ))
            except comtypes.COMError as e:
                # Endpoints can vanish mid-enumeration (headset switched off).
                log.debug("skipping endpoint: %s", e)
    by_container = {e.container: e.address for e in found if e.address and e.container}
    for e in found:
        if e.address is None and e.container in by_container:
            e.address = by_container[e.container]
    return found


def find_endpoints(query: str, endpoints: list[BtAudioEndpoint] | None = None) -> list[BtAudioEndpoint]:
    """Match by Bluetooth address (any separator) or by a substring of the endpoint name."""
    try:
        address = normalize_address(query)
    except ValueError:
        address = None
    if endpoints is None:
        endpoints = bluetooth_endpoints()
    if address is not None:
        return [e for e in endpoints if e.address == address]
    name = query.lower()
    return [e for e in endpoints if name in e.name.lower()]


def _render(query: str, endpoints: list[BtAudioEndpoint] | None = None) -> list[BtAudioEndpoint]:
    found = [e for e in find_endpoints(query, endpoints) if e.flow == "render"]
    if not found:
        raise LookupError(f"no Bluetooth audio endpoint matches {query!r}")
    return found


def connect(query: str) -> BtAudioEndpoint:
    """Reconnect the headset. Windows brings its other profiles up with A2DP."""
    endpoints = _render(query)
    primary = next((e for e in endpoints if e.profile == "a2dp"), endpoints[0])
    primary.connect()
    return primary


def disconnect(query: str) -> BtAudioEndpoint:
    """Disconnect every audio profile (A2DP and hands-free) of the headset."""
    endpoints = _render(query)
    errors = []
    for e in endpoints:
        try:
            e.disconnect()
        except comtypes.COMError as err:
            errors.append(err)
    if len(errors) == len(endpoints):
        raise errors[0]
    return endpoints[0]


def is_connected(query: str, endpoints: list[BtAudioEndpoint] | None = None) -> bool:
    return any(e.active for e in find_endpoints(query, endpoints) if e.flow == "render")


def connected_addresses(endpoints: list[BtAudioEndpoint] | None = None) -> set[str]:
    """Addresses of every headset with an active audio endpoint, from one enumeration."""
    if endpoints is None:
        endpoints = bluetooth_endpoints()
    return {e.address for e in endpoints if e.flow == "render" and e.active and e.address}


def _endpoint_active(endpoint_id: str) -> bool:
    try:
        return _enumerator().GetDevice(endpoint_id).GetState() == DEVICE_STATE_ACTIVE
    except comtypes.COMError:
        return False


def wait_connected(query: str, connected: bool = True, timeout: float = 10.0, interval: float = 0.3) -> bool:
    """Wait until the headset is (dis)connected.

    Resolves the endpoints once, then only polls their state, which is far
    cheaper than re-enumerating every audio device.
    """
    try:
        ids = [e.endpoint_id for e in _render(query)]
    except LookupError:
        return not connected
    deadline = time.monotonic() + timeout
    while True:
        state = any(_endpoint_active(i) for i in ids)
        if state == connected or time.monotonic() >= deadline:
            return state == connected
        time.sleep(interval)
