"""Ping a host with the Windows ICMP API (IcmpSendEcho in iphlpapi.dll).

This is the same function ping.exe uses inside, called straight from Python
with ctypes. It needs no Administrator rights, no extra package, and does not
read ping.exe text output (which changes with the Windows language).

The ctypes part sits behind the small IcmpApi protocol, so tests can put a
fake in its place and run without a network.
"""

from __future__ import annotations

import ctypes
import ipaddress
import logging
import socket
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from netScope import appConfig
from netScope.models.probeResult import ProbeResult, ProbeTarget
from netScope.services.ipv4Codec import ipv4ToNetworkDword

logger = logging.getLogger(__name__)

ipSuccess = 0
# Windows IP_STATUS codes, with a short readable message. Others are shown by number.
ipStatusMessages: dict[int, str] = {
    11001: "Reply buffer too small",
    11002: "Network unreachable",
    11003: "Host unreachable",
    11004: "Protocol unreachable",
    11005: "Port unreachable",
    11006: "No resources",
    11007: "Bad option",
    11008: "Hardware error",
    11009: "Packet too big",
    11010: "Timed out",
    11011: "Bad request",
    11012: "Bad route",
    11013: "TTL expired in transit",
    11014: "TTL expired during reassembly",
    11015: "Parameter problem",
    11016: "Source quench",
    11018: "Bad destination",
    11050: "General failure",
    1231: "Network location cannot be reached",
}

Resolver = Callable[[str], str]
Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True)
class EchoReply:
    """Raw answer to one echo request: the Windows status code and the time in ms."""

    status: int
    roundTripMs: int = 0


class IcmpApi(Protocol):
    """The one thing PingService needs from the operating system."""

    def sendEcho(self, addressIpv4: str, timeoutMs: int) -> EchoReply: ...


def describeStatus(status: int) -> str:
    """A short readable text for a Windows IP_STATUS code."""
    return ipStatusMessages.get(status, f"Ping failed (Windows status {status})")


def resolveIpv4(host: str) -> str:
    """Return the IPv4 address for a host name, or the address itself if it already is one.

    Raises OSError or ValueError when the name cannot be found.
    """
    host = host.strip()
    if not host:
        raise ValueError("no host name given")
    try:
        return str(ipaddress.IPv4Address(host))
    except ValueError:
        pass
    infos = socket.getaddrinfo(host, None, family=socket.AF_INET)
    if not infos:
        raise OSError(f"no IPv4 address for {host}")
    return str(infos[0][4][0])


def localNow() -> datetime:
    """The current local time, with its time zone attached."""
    return datetime.now().astimezone()


class _IpOptionInformation(ctypes.Structure):
    _fields_ = [
        ("Ttl", ctypes.c_ubyte),
        ("Tos", ctypes.c_ubyte),
        ("Flags", ctypes.c_ubyte),
        ("OptionsSize", ctypes.c_ubyte),
        ("OptionsData", ctypes.c_void_p),
    ]


class _IcmpEchoReply(ctypes.Structure):
    _fields_ = [
        ("Address", ctypes.c_ulong),
        ("Status", ctypes.c_ulong),
        ("RoundTripTime", ctypes.c_ulong),
        ("DataSize", ctypes.c_ushort),
        ("Reserved", ctypes.c_ushort),
        ("Data", ctypes.c_void_p),
        ("Options", _IpOptionInformation),
    ]


_invalidHandle = ctypes.c_void_p(-1).value


class WindowsIcmpApi:
    """The real ICMP layer: IcmpCreateFile, IcmpSendEcho, IcmpCloseHandle.

    Each call opens and closes its own handle, so several threads can ping at once.
    """

    payload = b"netScopePing" + b"abcdefghijklmnopqrst"  # 32 bytes, like ping.exe

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise OSError("the Windows ICMP API is only available on Windows")
        iphlpapi = ctypes.WinDLL("iphlpapi.dll", use_last_error=True)
        self._createFile = iphlpapi.IcmpCreateFile
        self._createFile.argtypes = []
        self._createFile.restype = ctypes.c_void_p
        self._sendEcho = iphlpapi.IcmpSendEcho
        self._sendEcho.argtypes = [
            ctypes.c_void_p,  # IcmpHandle
            ctypes.c_ulong,  # DestinationAddress
            ctypes.c_void_p,  # RequestData
            ctypes.c_ushort,  # RequestSize
            ctypes.c_void_p,  # RequestOptions
            ctypes.c_void_p,  # ReplyBuffer
            ctypes.c_ulong,  # ReplySize
            ctypes.c_ulong,  # Timeout
        ]
        self._sendEcho.restype = ctypes.c_ulong
        self._closeHandle = iphlpapi.IcmpCloseHandle
        self._closeHandle.argtypes = [ctypes.c_void_p]
        self._closeHandle.restype = ctypes.c_int

    def sendEcho(self, addressIpv4: str, timeoutMs: int) -> EchoReply:
        handle = self._createFile()
        if handle is None or handle == _invalidHandle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            request = ctypes.create_string_buffer(self.payload, len(self.payload))
            # Room for one reply, its copy of our data, and an ICMP error message.
            replySize = ctypes.sizeof(_IcmpEchoReply) + len(self.payload) + 8 + 64
            reply = ctypes.create_string_buffer(replySize)
            count = self._sendEcho(
                handle,
                ipv4ToNetworkDword(addressIpv4),
                request,
                len(self.payload),
                None,
                reply,
                replySize,
                timeoutMs,
            )
            if count == 0:
                return EchoReply(status=ctypes.get_last_error())
            echo = _IcmpEchoReply.from_buffer(reply)
            return EchoReply(status=echo.Status, roundTripMs=echo.RoundTripTime)
        finally:
            self._closeHandle(handle)


class PingService:
    """Ping one target and always return a ProbeResult - it never raises."""

    def __init__(
        self,
        icmpApi: IcmpApi | None = None,
        resolver: Resolver | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._icmpApi = icmpApi
        self._resolver = resolver or resolveIpv4
        self._clock = clock or localNow

    def ping(self, target: ProbeTarget, timeoutMs: int = appConfig.pingTimeoutMs) -> ProbeResult:
        timestamp = self._clock()
        try:
            address = self._resolver(target.address)
        except (OSError, UnicodeError, ValueError) as error:
            return _failed(timestamp, target, target.address, f"Cannot find host: {error}")
        try:
            reply = self._api().sendEcho(address, max(1, int(timeoutMs)))
        except Exception as error:  # noqa: BLE001 - a ping must never crash the caller
            logger.warning("Ping to %s (%s) failed: %s", target.name, address, error)
            return _failed(timestamp, target, address, f"Ping error: {error}")
        if reply.status != ipSuccess:
            return _failed(timestamp, target, address, describeStatus(reply.status))
        return ProbeResult(
            timestamp=timestamp,
            targetName=target.name,
            targetAddress=address,
            success=True,
            roundTripMs=float(reply.roundTripMs),
        )

    def _api(self) -> IcmpApi:
        if self._icmpApi is None:
            self._icmpApi = WindowsIcmpApi()
        return self._icmpApi


def _failed(timestamp: datetime, target: ProbeTarget, address: str, errorText: str) -> ProbeResult:
    return ProbeResult(
        timestamp=timestamp,
        targetName=target.name,
        targetAddress=address,
        success=False,
        roundTripMs=None,
        errorText=errorText,
    )
