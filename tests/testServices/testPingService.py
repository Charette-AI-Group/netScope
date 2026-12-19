"""Tests for pinging one host.

A fake ICMP layer stands in for Windows, so these run without a network.
Only the last test sends a real ping, to 127.0.0.1 (works even offline).
"""

from __future__ import annotations

import socket
import sys
from datetime import datetime

import pytest

from netScope.models.probeResult import ProbeTarget
from netScope.services.pingService import EchoReply, PingService, describeStatus, resolveIpv4

fixedTime = datetime(2026, 12, 17, 8, 0, 0)


class FakeIcmpApi:
    def __init__(self, reply: EchoReply | None = None, error: Exception | None = None) -> None:
        self.reply = reply or EchoReply(status=0, roundTripMs=12)
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def sendEcho(self, addressIpv4: str, timeoutMs: int) -> EchoReply:
        self.calls.append((addressIpv4, timeoutMs))
        if self.error is not None:
            raise self.error
        return self.reply


def makeService(api: FakeIcmpApi, resolver=None) -> PingService:
    return PingService(
        icmpApi=api, resolver=resolver or (lambda host: host), clock=lambda: fixedTime
    )


def testASuccessfulReplyGivesTheRoundTripTime() -> None:
    api = FakeIcmpApi(EchoReply(status=0, roundTripMs=23))

    result = makeService(api).ping(ProbeTarget("Cloudflare", "1.1.1.1"), timeoutMs=500)

    assert result.success is True
    assert result.roundTripMs == 23.0
    assert result.errorText is None
    assert result.timestamp == fixedTime
    assert result.targetName == "Cloudflare"
    assert result.targetAddress == "1.1.1.1"
    assert api.calls == [("1.1.1.1", 500)]


def testATimeoutIsAFailedResult() -> None:
    api = FakeIcmpApi(EchoReply(status=11010))

    result = makeService(api).ping(ProbeTarget("Google", "8.8.8.8"))

    assert result.success is False
    assert result.roundTripMs is None
    assert result.errorText == "Timed out"


def testAnUnknownStatusIsReportedByNumber() -> None:
    assert "12345" in describeStatus(12345)


def testAHostNameIsResolvedBeforePinging() -> None:
    api = FakeIcmpApi()

    result = makeService(api, resolver=lambda host: "93.184.216.34").ping(
        ProbeTarget("Example", "example.com")
    )

    assert api.calls[0][0] == "93.184.216.34"
    assert result.targetAddress == "93.184.216.34"


def testABadHostNameIsAFailedResultNotAnException() -> None:
    def failingResolver(host: str) -> str:
        raise socket.gaierror(11001, "getaddrinfo failed")

    api = FakeIcmpApi()

    result = makeService(api, resolver=failingResolver).ping(ProbeTarget("Bad", "no.such.host"))

    assert result.success is False
    assert result.errorText is not None and result.errorText.startswith("Cannot find host")
    assert result.targetAddress == "no.such.host"
    assert api.calls == []


def testAnErrorInsideTheIcmpLayerIsAFailedResult() -> None:
    api = FakeIcmpApi(error=OSError("handle problem"))

    result = makeService(api).ping(ProbeTarget("Router", "192.168.1.1"))

    assert result.success is False
    assert "handle problem" in (result.errorText or "")


def testTheTimeoutIsNeverBelowOneMillisecond() -> None:
    api = FakeIcmpApi()

    makeService(api).ping(ProbeTarget("Router", "192.168.1.1"), timeoutMs=0)

    assert api.calls[0][1] == 1


def testResolveIpv4KeepsAnAddressAsItIs() -> None:
    assert resolveIpv4(" 8.8.8.8 ") == "8.8.8.8"


def testResolveIpv4RejectsAnEmptyName() -> None:
    with pytest.raises(ValueError):
        resolveIpv4("   ")


@pytest.mark.skipif(sys.platform != "win32", reason="uses the Windows ICMP API")
def testARealPingToLoopbackWorks() -> None:
    result = PingService().ping(ProbeTarget("Loopback", "127.0.0.1"), timeoutMs=1000)

    assert result.success is True, result.errorText
    assert result.roundTripMs is not None and result.roundTripMs >= 0
