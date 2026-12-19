"""Parse Windows ETW TcpIp/UdpIp MOF payloads and aggregate per-connection speeds.

Pure Python with no ctypes or Qt, so it can be unit-tested offline.
"""

from __future__ import annotations

import ipaddress
import logging
import struct
import threading
from collections.abc import Callable
from dataclasses import dataclass

import psutil

from netScope.models.connectionEntry import ConnectionSpeedSample
from netScope.services.activity.connectionsService import (
    isLoopback,
    maxCachedPids,
    processName,
    systemName,
    systemPids,
    unknownName,
)

logger = logging.getLogger(__name__)

tcpIpGuid = "9a280ac0-c8e0-11d1-84e2-00c04fb998a2"
udpIpGuid = "bf3a50c5-a9c9-4988-a005-2df0b7c80f80"

opcodeSendIpv4 = 10
opcodeRecvIpv4 = 11
opcodeSendIpv6 = 26
opcodeRecvIpv6 = 27

directionSend = "send"
directionRecv = "recv"

ipv4HeaderFormat = "<II4s4sHH"
ipv4HeaderSize = struct.calcsize(ipv4HeaderFormat)
ipv6HeaderFormat = "<II16s16sHH"
ipv6HeaderSize = struct.calcsize(ipv6HeaderFormat)

_opcodeMap: dict[int, tuple[bool, str]] = {
    opcodeSendIpv4: (False, directionSend),
    opcodeRecvIpv4: (False, directionRecv),
    opcodeSendIpv6: (True, directionSend),
    opcodeRecvIpv6: (True, directionRecv),
}


@dataclass(frozen=True, slots=True)
class NetworkEvent:
    """One parsed TCP or UDP send/receive event from Windows ETW."""

    pid: int
    remoteIp: str
    remotePort: int
    protocol: str
    direction: str
    byteCount: int


def formatIpv4(rawBytes: bytes) -> str:
    return str(ipaddress.IPv4Address(rawBytes))


def formatIpv6(rawBytes: bytes) -> str:
    address = ipaddress.IPv6Address(rawBytes)
    if address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return str(address)


def parseNetworkEvent(providerGuid: str, opcode: int, userData: bytes) -> NetworkEvent | None:
    """Decode one TcpIp or UdpIp MOF payload into a NetworkEvent, or None if not relevant."""
    guid = providerGuid.lower()
    if guid == tcpIpGuid:
        protocol = "TCP"
    elif guid == udpIpGuid:
        protocol = "UDP"
    else:
        return None

    opcodeInfo = _opcodeMap.get(opcode)
    if opcodeInfo is None:
        return None
    isIpv6, direction = opcodeInfo

    if isIpv6:
        if len(userData) < ipv6HeaderSize:
            return None
        pid, byteCount, daddr, _saddr, dportNet, _sportNet = struct.unpack_from(
            ipv6HeaderFormat, userData, 0
        )
        remoteIp = formatIpv6(daddr)
    else:
        if len(userData) < ipv4HeaderSize:
            return None
        pid, byteCount, daddr, _saddr, dportNet, _sportNet = struct.unpack_from(
            ipv4HeaderFormat, userData, 0
        )
        remoteIp = formatIpv4(daddr)

    if byteCount == 0 or isLoopback(remoteIp):
        return None

    remotePort = socketNtohs(dportNet)
    return NetworkEvent(
        pid=pid,
        remoteIp=remoteIp,
        remotePort=remotePort,
        protocol=protocol,
        direction=direction,
        byteCount=byteCount,
    )


def socketNtohs(netPort: int) -> int:
    """Convert a 16-bit port from network byte order (big-endian) to host byte order."""
    return ((netPort & 0xFF) << 8) | ((netPort >> 8) & 0xFF)


class TrafficAggregator:
    """Thread-safe byte counter that flushes per-connection Kbps samples."""

    def __init__(self, processNameProvider: Callable[[int], str] | None = None) -> None:
        self._processName = processNameProvider or processName
        self._lock = threading.Lock()
        self._totals: dict[tuple[int, str, int, str], list[int]] = {}
        self._pidNames: dict[int, str] = {}

    def record(self, event: NetworkEvent) -> None:
        """Add one ETW event to the current measurement window."""
        key = (event.pid, event.remoteIp, event.remotePort, event.protocol)
        with self._lock:
            bucket = self._totals.get(key)
            if bucket is None:
                bucket = [0, 0]
                self._totals[key] = bucket
            if event.direction == directionRecv:
                bucket[0] += event.byteCount
            else:
                bucket[1] += event.byteCount

    def flush(self, elapsedSeconds: float) -> list[ConnectionSpeedSample]:
        """Reset the current window and return Kbps samples grouped by program and destination."""
        with self._lock:
            snapshot = self._totals
            self._totals = {}
        if not snapshot or elapsedSeconds <= 0:
            return []

        merged: dict[tuple[str, str, int, str], list[int]] = {}
        for (pid, remoteIp, remotePort, protocol), (recvBytes, sendBytes) in snapshot.items():
            program = self._nameOf(pid)
            mergeKey = (program, remoteIp, remotePort, protocol)
            pair = merged.get(mergeKey)
            if pair is None:
                merged[mergeKey] = [recvBytes, sendBytes]
            else:
                pair[0] += recvBytes
                pair[1] += sendBytes

        factor = 8.0 / 1000.0 / elapsedSeconds
        samples = [
            ConnectionSpeedSample(
                programName=program,
                remoteIp=remoteIp,
                remotePort=remotePort,
                protocol=protocol,
                receivingKbps=recvBytes * factor,
                sendingKbps=sendBytes * factor,
            )
            for (program, remoteIp, remotePort, protocol), (recvBytes, sendBytes) in merged.items()
        ]
        samples.sort(
            key=lambda s: (
                -(s.receivingKbps + s.sendingKbps),
                s.programName.lower(),
                s.remoteIp,
                s.remotePort,
            )
        )
        return samples

    def _nameOf(self, pid: int) -> str:
        if pid in systemPids:
            return systemName
        if pid in self._pidNames:
            return self._pidNames[pid]
        try:
            name = self._processName(pid) or unknownName
        except psutil.AccessDenied:
            name = unknownName
        except psutil.NoSuchProcess, psutil.ZombieProcess:
            return unknownName
        except Exception as error:  # noqa: BLE001
            logger.debug("Could not read process name for pid %s: %s", pid, error)
            return unknownName
        if len(self._pidNames) >= maxCachedPids:
            self._pidNames.clear()
        self._pidNames[pid] = name
        return name
