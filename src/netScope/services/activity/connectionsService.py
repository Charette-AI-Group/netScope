"""List the open network connections of this PC, grouped by program and destination.

Uses psutil, which works without Administrator rights. Some programs belong to
Windows and cannot be named without Admin rights; they are shown as "System"
or "Unknown" instead of failing.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import psutil

from netScope.models.connectionEntry import ConnectionEntry
from netScope.services.activity.hostLookupService import HostLookupService

logger = logging.getLogger(__name__)

systemName = "System"
unknownName = "Unknown"
systemPids = (0, 4)
maxCachedPids = 2000


class HostLookup(Protocol):
    def lookup(self, ip: str) -> str: ...


@dataclass(frozen=True, slots=True)
class RawConnection:
    """The parts of one socket that matter here."""

    remoteIp: str
    remotePort: int
    protocol: str
    status: str
    pid: int | None


def readConnections() -> list[RawConnection]:
    """All internet sockets Windows knows about, reduced to RawConnection."""
    raw = []
    for conn in psutil.net_connections(kind="inet"):
        remote = conn.raddr
        if not remote:
            raw.append(RawConnection("", 0, protocolOf(conn.type), conn.status, conn.pid))
            continue
        raw.append(
            RawConnection(
                remoteIp=str(remote.ip),
                remotePort=int(remote.port),
                protocol=protocolOf(conn.type),
                status=conn.status,
                pid=conn.pid,
            )
        )
    return raw


def protocolOf(socketType: int) -> str:
    return "UDP" if socketType == socket.SOCK_DGRAM else "TCP"


def processName(pid: int) -> str:
    return psutil.Process(pid).name()


def isLoopback(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip.split("%")[0]).is_loopback
    except ValueError:
        return False


class ConnectionsService:
    """Builds the list of ConnectionEntry shown in the table."""

    def __init__(
        self,
        connectionsProvider: Callable[[], list[RawConnection]] | None = None,
        processNameProvider: Callable[[int], str] | None = None,
        hostLookup: HostLookup | None = None,
    ) -> None:
        self._connections = connectionsProvider or readConnections
        self._processName = processNameProvider or processName
        self.hostLookup: HostLookup = hostLookup or HostLookupService()
        self._pidNames: dict[int, str] = {}

    def snapshot(self) -> list[ConnectionEntry]:
        """The current connections, grouped and sorted. Never raises for one bad entry."""
        groups: dict[tuple[str, str, int, str], int] = {}
        for conn in self._connections():
            if not conn.remoteIp or conn.status == "LISTEN" or isLoopback(conn.remoteIp):
                continue
            key = (self._nameOf(conn.pid), conn.remoteIp, conn.remotePort, conn.protocol)
            groups[key] = groups.get(key, 0) + 1

        entries = [
            ConnectionEntry(
                programName=program,
                remoteIp=ip,
                remoteHost=self.hostLookup.lookup(ip),
                remotePort=port,
                protocol=protocol,
                connectionCount=count,
            )
            for (program, ip, port, protocol), count in groups.items()
        ]
        entries.sort(
            key=lambda e: (
                e.programName.lower(),
                (e.remoteHost or e.remoteIp).lower(),
                e.remotePort,
                e.protocol,
            )
        )
        return entries

    def _nameOf(self, pid: int | None) -> str:
        if pid is None:
            return unknownName
        if pid in systemPids:
            return systemName
        if pid in self._pidNames:
            return self._pidNames[pid]
        try:
            name = self._processName(pid) or unknownName
        except psutil.AccessDenied:
            name = unknownName
        except psutil.NoSuchProcess, psutil.ZombieProcess:
            return unknownName  # already gone: do not remember it
        except Exception as error:  # noqa: BLE001
            logger.debug("Could not read the name of process %s: %s", pid, error)
            return unknownName
        if len(self._pidNames) >= maxCachedPids:
            self._pidNames.clear()
        self._pidNames[pid] = name
        return name
