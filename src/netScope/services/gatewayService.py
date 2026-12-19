"""Find the router (default gateway) IPv4 address on Windows.

Windows is asked, with GetBestRoute from iphlpapi.dll, which way it would send
traffic to an internet address. The "next hop" on that route is the router.
No Administrator rights and no reading of ipconfig or route text (which
changes with the Windows language).
"""

from __future__ import annotations

import ctypes
import logging
import sys
from collections.abc import Callable

from netScope import appConfig
from netScope.services.ipv4Codec import ipv4ToNetworkDword, networkDwordToIpv4

logger = logging.getLogger(__name__)

# Takes a destination IPv4 address, returns the next hop IPv4 address or None.
RouteLookup = Callable[[str], str | None]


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


def windowsNextHop(destination: str) -> str | None:
    """Ask Windows for the next hop toward destination, or None if there is no route."""
    if sys.platform != "win32":
        return None
    iphlpapi = ctypes.WinDLL("iphlpapi.dll")
    getBestRoute = iphlpapi.GetBestRoute
    getBestRoute.argtypes = [ctypes.c_ulong, ctypes.c_ulong, ctypes.POINTER(_MibIpForwardRow)]
    getBestRoute.restype = ctypes.c_ulong
    row = _MibIpForwardRow()
    errorCode = getBestRoute(ipv4ToNetworkDword(destination), 0, ctypes.byref(row))
    if errorCode != 0:
        logger.debug("GetBestRoute to %s failed with code %s", destination, errorCode)
        return None
    return networkDwordToIpv4(row.dwForwardNextHop)


def findDefaultGateway(
    lookup: RouteLookup | None = None,
    probeAddress: str = appConfig.gatewayProbeAddress,
) -> str | None:
    """Return the router IPv4 address, or None if it cannot be found. Never raises."""
    try:
        nextHop = (lookup or windowsNextHop)(probeAddress)
    except Exception as error:  # noqa: BLE001 - "not found" is the honest answer
        logger.warning("Could not look up the router address: %s", error)
        return None
    # 0.0.0.0, or the destination itself, means "directly connected": no router in between.
    if not nextHop or nextHop in ("0.0.0.0", probeAddress):
        return None
    return nextHop
