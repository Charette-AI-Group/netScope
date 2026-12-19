"""Tests for finding the router address. A fake route lookup stands in for Windows."""

from __future__ import annotations

from netScope.services.gatewayService import findDefaultGateway
from netScope.services.ipv4Codec import ipv4ToNetworkDword, networkDwordToIpv4


def testTheNextHopIsTheRouter() -> None:
    asked: list[str] = []

    def lookup(destination: str) -> str | None:
        asked.append(destination)
        return "192.168.1.1"

    assert findDefaultGateway(lookup, probeAddress="1.1.1.1") == "192.168.1.1"
    assert asked == ["1.1.1.1"]


def testNoRouteMeansNoRouter() -> None:
    assert findDefaultGateway(lambda destination: None) is None


def testADirectlyConnectedRouteMeansNoRouter() -> None:
    assert findDefaultGateway(lambda destination: "0.0.0.0") is None
    assert findDefaultGateway(lambda destination: destination, probeAddress="1.1.1.1") is None


def testALookupErrorMeansNoRouterNotACrash() -> None:
    def brokenLookup(destination: str) -> str | None:
        raise OSError("iphlpapi missing")

    assert findDefaultGateway(brokenLookup) is None


def testIpv4NumbersUseNetworkByteOrder() -> None:
    assert ipv4ToNetworkDword("1.2.3.4") == 0x04030201
    assert networkDwordToIpv4(0x0101A8C0) == "192.168.1.1"
