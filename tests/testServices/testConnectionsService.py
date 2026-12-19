"""Tests for listing and grouping active connections. Offline, with fake sources."""

from __future__ import annotations

import psutil

from netScope.services.activity.connectionsService import (
    ConnectionsService,
    RawConnection,
    isLoopback,
)


class FakeLookup:
    def __init__(self, names: dict[str, str] | None = None) -> None:
        self.names = names or {}

    def lookup(self, ip: str) -> str:
        return self.names.get(ip, "")


def conn(ip: str, port: int = 443, protocol: str = "TCP", status: str = "ESTABLISHED", pid=100):
    return RawConnection(ip, port, protocol, status, pid)


def makeService(connections, names=None, lookup=None) -> ConnectionsService:
    names = names or {}

    def processName(pid: int) -> str:
        result = names.get(pid, "app.exe")
        if isinstance(result, Exception):
            raise result
        return result

    return ConnectionsService(lambda: list(connections), processName, lookup or FakeLookup())


def testListenAndLoopbackAndNoRemoteAddressAreSkipped() -> None:
    service = makeService(
        [
            conn("", status="LISTEN"),
            conn("8.8.8.8", status="LISTEN"),
            conn("127.0.0.1"),
            conn("::1"),
            conn("1.1.1.1"),
        ]
    )
    entries = service.snapshot()
    assert [e.remoteIp for e in entries] == ["1.1.1.1"]


def testDuplicatesAreGroupedWithACount() -> None:
    service = makeService([conn("1.1.1.1"), conn("1.1.1.1"), conn("1.1.1.1", protocol="UDP")])
    entries = service.snapshot()
    assert sorted((e.protocol, e.connectionCount) for e in entries) == [("TCP", 2), ("UDP", 1)]


def testProcessNamesForSystemUnknownAndErrors() -> None:
    service = makeService(
        [
            conn("1.1.1.1", pid=4),
            conn("1.1.1.2", pid=0),
            conn("1.1.1.3", pid=None),
            conn("1.1.1.4", pid=10),
            conn("1.1.1.5", pid=11),
            conn("1.1.1.6", pid=12),
        ],
        names={
            10: psutil.AccessDenied(10),
            11: psutil.NoSuchProcess(11),
            12: "chrome.exe",
        },
    )
    byIp = {e.remoteIp: e.programName for e in service.snapshot()}
    assert byIp["1.1.1.1"] == "System"
    assert byIp["1.1.1.2"] == "System"
    assert byIp["1.1.1.3"] == "Unknown"
    assert byIp["1.1.1.4"] == "Unknown"
    assert byIp["1.1.1.5"] == "Unknown"
    assert byIp["1.1.1.6"] == "chrome.exe"


def testEntriesAreSortedByProgramThenDestinationThenPort() -> None:
    service = makeService(
        [
            conn("1.1.1.1", 443, pid=1),
            conn("1.1.1.1", 80, pid=1),
            conn("9.9.9.9", 443, pid=2),
            conn("8.8.8.8", 53, pid=3),
        ],
        names={1: "zeta.exe", 2: "Alpha.exe", 3: "beta.exe"},
    )
    entries = service.snapshot()
    assert [e.programName for e in entries] == ["Alpha.exe", "beta.exe", "zeta.exe", "zeta.exe"]
    assert [e.remotePort for e in entries[2:]] == [80, 443]


def testTheResolvedNameIsUsedForSortingAndShown() -> None:
    service = makeService(
        [conn("1.1.1.1", pid=1), conn("2.2.2.2", pid=1)],
        lookup=FakeLookup({"1.1.1.1": "zzz.example", "2.2.2.2": "aaa.example"}),
    )
    entries = service.snapshot()
    assert [e.remoteHost for e in entries] == ["aaa.example", "zzz.example"]


def testLoopbackDetection() -> None:
    assert isLoopback("127.0.0.5")
    assert isLoopback("::1")
    assert not isLoopback("192.168.0.1")
    assert not isLoopback("not an ip")


def testTheRealSnapshotWorksWithoutAdmin() -> None:
    service = ConnectionsService()
    try:
        entries = service.snapshot()
        assert isinstance(entries, list)
    finally:
        service.hostLookup.shutdown()
