"""Find which network this PC is using: its name, adapter and router.

The network name comes from the Windows Network List Manager (COM). This works
without Administrator rights, also when Windows Location is off. Reading the
Wi-Fi name directly (wlanapi.dll, netsh) is blocked in that case.
The adapter and router come from the route Windows would use to reach the
internet (GetBestRoute), like the router test in Dropouts Monitoring.
Nothing here raises: when something cannot be read, the answer is simply
less detailed, or "Offline".
"""

from __future__ import annotations

import ctypes
import logging
import sys
from collections.abc import Callable
from ctypes import POINTER, byref, c_void_p, wintypes

from netScope.models.activeNetwork import ActiveNetworkInfo
from netScope.services.gatewayService import findDefaultGateway
from netScope.services.ipv4Codec import ipv4ToNetworkDword, networkDwordToIpv4

logger = logging.getLogger(__name__)

internetProbeAddress = "1.1.1.1"

# Returns the connected network names, the ones with internet first.
NetworkNamesProvider = Callable[[], list[str]]
# Returns (router address or "", adapter name) of the route to the internet.
RouteProvider = Callable[[], tuple[str, str]]


# ---- Windows Network List Manager (COM) ----

_networkListManagerClsid = "{DCB00C01-570F-4A9B-8D69-199FDBA5723B}"
_networkListManagerIid = "{DCB00000-570F-4A9B-8D69-199FDBA5723B}"
_enumVariantIid = "{00020404-0000-0000-C000-000000000046}"
_nullIid = "{00000000-0000-0000-0000-000000000000}"
_connectedNetworks = 1
_dispIdNewEnum = -4
_dispatchMethod = 1
_dispatchPropertyGet = 2
_vtUnknown = 13
_vtDispatch = 9
_coinitApartmentThreaded = 0x2
_rpcEChangedMode = -2147417850  # COM already started on this thread in another mode


class _Guid(ctypes.Structure):
    _fields_ = [
        ("data1", ctypes.c_ulong),
        ("data2", ctypes.c_ushort),
        ("data3", ctypes.c_ushort),
        ("data4", ctypes.c_ubyte * 8),
    ]

    def __init__(self, text: str) -> None:
        super().__init__()
        ctypes.oledll.ole32.CLSIDFromString(text, byref(self))


class _DispParams(ctypes.Structure):
    _fields_ = [
        ("rgvarg", c_void_p),
        ("rgdispidNamedArgs", c_void_p),
        ("cArgs", ctypes.c_uint),
        ("cNamedArgs", ctypes.c_uint),
    ]


class _Variant(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("reserved1", ctypes.c_ushort),
        ("reserved2", ctypes.c_ushort),
        ("reserved3", ctypes.c_ushort),
        ("data", c_void_p),
        ("padding", c_void_p),
    ]


def _method(obj: c_void_p, index: int, *argtypes: object) -> object:
    vtable = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)  # type: ignore[valid-type]
    return prototype(vtable[index])


def _release(obj: c_void_p | None) -> None:
    if obj:
        ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(
            ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents[2]
        )(obj)


def _getDispid(dispatch: c_void_p, name: str) -> int | None:
    names = (ctypes.c_wchar_p * 1)(name)
    dispid = ctypes.c_long()
    call = _method(
        dispatch,
        5,
        POINTER(_Guid),
        POINTER(ctypes.c_wchar_p),
        ctypes.c_uint,
        ctypes.c_ulong,
        POINTER(ctypes.c_long),
    )
    if call(dispatch, byref(_Guid(_nullIid)), names, 1, 0, byref(dispid)) != 0:  # type: ignore[operator]
        return None
    return int(dispid.value)


def _invoke(dispatch: c_void_p, dispid: int, flags: int) -> _Variant | None:
    result = _Variant()
    params = _DispParams()
    call = _method(
        dispatch,
        6,
        ctypes.c_long,
        POINTER(_Guid),
        ctypes.c_ulong,
        ctypes.c_ushort,
        POINTER(_DispParams),
        POINTER(_Variant),
        c_void_p,
        c_void_p,
    )
    hresult = call(  # type: ignore[operator]
        dispatch, dispid, byref(_Guid(_nullIid)), 0, flags, byref(params), byref(result), None, None
    )
    return result if hresult == 0 else None


def _networkName(dispatch: c_void_p) -> str:
    dispid = _getDispid(dispatch, "GetName")
    if dispid is None:
        return ""
    result = _invoke(dispatch, dispid, _dispatchMethod)
    if result is None or not result.data:
        return ""
    try:
        return ctypes.wstring_at(result.data)
    finally:
        ctypes.windll.oleaut32.SysFreeString(ctypes.c_void_p(result.data))


def _networkFlag(dispatch: c_void_p, name: str) -> bool:
    dispid = _getDispid(dispatch, name)
    if dispid is None:
        return False
    result = _invoke(dispatch, dispid, _dispatchMethod | _dispatchPropertyGet)
    if result is None:
        return False
    # VARIANT_BOOL: the low 16 bits sit where the pointer data begins.
    return ctypes.c_int16.from_address(ctypes.addressof(result) + _Variant.data.offset).value != 0


def windowsNetworkNames() -> list[str]:
    """Names of the connected Windows networks, those with internet first."""
    if sys.platform != "win32":
        return []
    ole32 = ctypes.oledll.ole32
    initialized = False
    try:
        hresult = ole32.CoInitializeEx(None, _coinitApartmentThreaded)
        initialized = hresult >= 0
    except OSError as error:
        if getattr(error, "winerror", None) != _rpcEChangedMode:
            raise
    manager = c_void_p()
    networks = c_void_p()
    enumUnknown = c_void_p()
    enumerator = c_void_p()
    found: list[tuple[bool, str]] = []
    try:
        ole32.CoCreateInstance(
            byref(_Guid(_networkListManagerClsid)),
            None,
            1,
            byref(_Guid(_networkListManagerIid)),
            byref(manager),
        )
        getNetworks = _method(manager, 7, ctypes.c_int, POINTER(c_void_p))
        if getNetworks(manager, _connectedNetworks, byref(networks)) != 0:  # type: ignore[operator]
            return []
        newEnum = _invoke(networks, _dispIdNewEnum, _dispatchPropertyGet)
        if newEnum is None or newEnum.vt != _vtUnknown or not newEnum.data:
            return []
        enumUnknown = c_void_p(newEnum.data)
        queryInterface = _method(enumUnknown, 0, POINTER(_Guid), POINTER(c_void_p))
        if queryInterface(enumUnknown, byref(_Guid(_enumVariantIid)), byref(enumerator)) != 0:  # type: ignore[operator]
            return []
        while True:
            item = _Variant()
            fetched = wintypes.ULONG()
            nextItem = _method(
                enumerator, 3, ctypes.c_ulong, POINTER(_Variant), POINTER(wintypes.ULONG)
            )
            if nextItem(enumerator, 1, byref(item), byref(fetched)) != 0 or fetched.value == 0:  # type: ignore[operator]
                break
            if item.vt not in (_vtDispatch, _vtUnknown) or not item.data:
                continue
            dispatch = c_void_p(item.data)
            try:
                name = _networkName(dispatch)
                if name:
                    found.append((_networkFlag(dispatch, "IsConnectedToInternet"), name))
            finally:
                _release(dispatch)
    finally:
        for obj in (enumerator, enumUnknown, networks, manager):
            _release(obj)
        if initialized:
            ole32.CoUninitialize()
    found.sort(key=lambda pair: not pair[0])
    return [name for _internet, name in found]


# ---- route to the internet: router and adapter ----


class _MibIpForwardRow(ctypes.Structure):
    _fields_ = [
        (fieldName, ctypes.c_ulong)
        for fieldName in (
            "dwForwardDest",
            "dwForwardMask",
            "dwForwardPolicy",
            "dwForwardNextHop",
            "dwForwardIfIndex",
            "dwForwardType",
            "dwForwardProto",
            "dwForwardAge",
            "dwForwardNextHopAS",
            "dwForwardMetric1",
            "dwForwardMetric2",
            "dwForwardMetric3",
            "dwForwardMetric4",
            "dwForwardMetric5",
        )
    ]


def _adapterNameOfIndex(index: int) -> str:
    iphlpapi = ctypes.WinDLL("iphlpapi")
    luid = ctypes.c_uint64()
    if iphlpapi.ConvertInterfaceIndexToLuid(index, byref(luid)) != 0:
        return ""
    alias = ctypes.create_unicode_buffer(257)
    if iphlpapi.ConvertInterfaceLuidToAlias(byref(luid), alias, 257) != 0:
        return ""
    return alias.value


def windowsInternetRoute() -> tuple[str, str]:
    """(router address, adapter name) of the route to the internet. "" when unknown."""
    if sys.platform != "win32":
        return "", ""
    iphlpapi = ctypes.WinDLL("iphlpapi.dll")
    row = _MibIpForwardRow()
    if iphlpapi.GetBestRoute(ipv4ToNetworkDword(internetProbeAddress), 0, byref(row)) != 0:
        return "", ""
    nextHop = networkDwordToIpv4(row.dwForwardNextHop)
    router = "" if nextHop in ("0.0.0.0", internetProbeAddress) else nextHop
    return router, _adapterNameOfIndex(row.dwForwardIfIndex)


class ActiveNetworkService:
    """Reads the current network. Never raises."""

    def __init__(
        self,
        networkNamesProvider: NetworkNamesProvider | None = None,
        routeProvider: RouteProvider | None = None,
    ) -> None:
        self._networkNames = networkNamesProvider or windowsNetworkNames
        self._route = routeProvider or windowsInternetRoute

    def read(self) -> ActiveNetworkInfo:
        try:
            names = list(self._networkNames())
        except Exception as error:  # noqa: BLE001
            logger.debug("Could not read the network name: %s", error)
            names = []
        try:
            router, adapter = self._route()
        except Exception as error:  # noqa: BLE001
            logger.debug("Could not read the internet route: %s", error)
            router, adapter = "", ""
        if not names and not router:
            # No known network and no router: fall back to the router lookup used elsewhere.
            router = findDefaultGateway() or ""
        connected = bool(names or router)
        return ActiveNetworkInfo(
            networkName=names[0] if names else "",
            adapterName=adapter,
            gatewayIp=router,
            isConnected=connected,
        )
