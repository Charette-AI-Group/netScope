"""Tests for cached background reverse lookups."""

from __future__ import annotations

import threading
import time

from netScope.services.activity.hostLookupService import HostLookupService


def waitFor(lookup: HostLookupService, ip: str) -> None:
    deadline = time.monotonic() + 5
    while not lookup.isResolved(ip) and time.monotonic() < deadline:
        time.sleep(0.01)


def testALookupAnswersAtOnceAndTheNameArrivesLater() -> None:
    lookup = HostLookupService(resolver=lambda ip: "example.com")
    try:
        assert lookup.lookup("1.2.3.4") == ""
        waitFor(lookup, "1.2.3.4")
        assert lookup.lookup("1.2.3.4") == "example.com"
    finally:
        lookup.shutdown()


def testLookupDoesNotWaitForASlowResolver() -> None:
    release = threading.Event()

    def slow(ip: str) -> str:
        release.wait(5)
        return "slow.example"

    lookup = HostLookupService(resolver=slow)
    try:
        started = time.monotonic()
        assert lookup.lookup("1.2.3.4") == ""
        assert time.monotonic() - started < 0.5
    finally:
        release.set()
        lookup.shutdown()


def testAFailedLookupIsCachedAndNotRepeated() -> None:
    calls: list[str] = []

    def failing(ip: str) -> str:
        calls.append(ip)
        raise OSError("no name")

    lookup = HostLookupService(resolver=failing)
    try:
        lookup.lookup("9.9.9.9")
        waitFor(lookup, "9.9.9.9")
        for _ in range(3):
            assert lookup.lookup("9.9.9.9") == ""
        time.sleep(0.05)
        assert calls == ["9.9.9.9"]
    finally:
        lookup.shutdown()


def testAnIpIsQueuedOnlyOnce() -> None:
    calls: list[str] = []
    gate = threading.Event()

    def slow(ip: str) -> str:
        calls.append(ip)
        gate.wait(5)
        return "x"

    lookup = HostLookupService(resolver=slow)
    try:
        for _ in range(5):
            lookup.lookup("1.1.1.1")
        gate.set()
        waitFor(lookup, "1.1.1.1")
        assert calls == ["1.1.1.1"]
    finally:
        gate.set()
        lookup.shutdown()


def testShutdownIsSafeAndLookupsAfterItGiveNothing() -> None:
    lookup = HostLookupService(resolver=lambda ip: "a")
    lookup.shutdown()
    lookup.shutdown()
    assert lookup.lookup("1.2.3.4") == ""


def testAnEmptyAddressGivesNothing() -> None:
    lookup = HostLookupService()
    try:
        assert lookup.lookup("") == ""
    finally:
        lookup.shutdown()
