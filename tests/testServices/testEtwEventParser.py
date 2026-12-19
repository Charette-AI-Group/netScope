"""Tests for Windows ETW TcpIp/UdpIp MOF parsing and TrafficAggregator."""

from __future__ import annotations

import ipaddress
import struct

import psutil

from netScope.services.activity.etwEventParser import (
    TrafficAggregator,
    directionRecv,
    directionSend,
    opcodeRecvIpv4,
    opcodeRecvIpv6,
    opcodeSendIpv4,
    opcodeSendIpv6,
    parseNetworkEvent,
    tcpIpGuid,
    udpIpGuid,
)


def packIpv4(pid: int, size: int, remoteIp: str, remotePort: int, localIp="192.168.0.10") -> bytes:
    return struct.pack(
        "<II4s4s",
        pid,
        size,
        ipaddress.IPv4Address(remoteIp).packed,
        ipaddress.IPv4Address(localIp).packed,
    ) + struct.pack(">HH", remotePort, 54321)


def packIpv6(pid: int, size: int, remoteIp: str, remotePort: int, localIp="2001:db8::1") -> bytes:
    return struct.pack(
        "<II16s16s",
        pid,
        size,
        ipaddress.IPv6Address(remoteIp).packed,
        ipaddress.IPv6Address(localIp).packed,
    ) + struct.pack(">HH", remotePort, 54321)


def testParsesTcpIpv4SendAndRecv() -> None:
    sendEvent = parseNetworkEvent(tcpIpGuid, opcodeSendIpv4, packIpv4(1234, 1500, "1.1.1.1", 443))
    assert sendEvent is not None
    assert sendEvent.pid == 1234
    assert sendEvent.byteCount == 1500
    assert sendEvent.remoteIp == "1.1.1.1"
    assert sendEvent.remotePort == 443
    assert sendEvent.protocol == "TCP"
    assert sendEvent.direction == directionSend

    recvEvent = parseNetworkEvent(
        tcpIpGuid.upper(), opcodeRecvIpv4, packIpv4(42, 800, "8.8.8.8", 8009)
    )
    assert recvEvent is not None
    assert recvEvent.remotePort == 8009
    assert recvEvent.direction == directionRecv


def testParsesUdpAndIpv6Events() -> None:
    udpEvent = parseNetworkEvent(udpIpGuid, opcodeSendIpv4, packIpv4(99, 512, "9.9.9.9", 53))
    assert udpEvent is not None
    assert udpEvent.protocol == "UDP"
    assert udpEvent.remotePort == 53

    ipv6Event = parseNetworkEvent(
        tcpIpGuid, opcodeRecvIpv6, packIpv6(77, 2048, "2606:4700:4700::1111", 443)
    )
    assert ipv6Event is not None
    assert ipv6Event.remoteIp == "2606:4700:4700::1111"
    assert ipv6Event.direction == directionRecv

    mappedEvent = parseNetworkEvent(
        udpIpGuid, opcodeSendIpv6, packIpv6(77, 256, "::ffff:140.82.112.25", 443)
    )
    assert mappedEvent is not None
    assert mappedEvent.remoteIp == "140.82.112.25"


def testIgnoresInvalidShortZeroAndLoopbackEvents() -> None:
    assert (
        parseNetworkEvent(
            "00000000-0000-0000-0000-000000000000", opcodeSendIpv4, packIpv4(1, 10, "1.1.1.1", 80)
        )
        is None
    )
    assert parseNetworkEvent(tcpIpGuid, 99, packIpv4(1, 10, "1.1.1.1", 80)) is None
    assert parseNetworkEvent(tcpIpGuid, opcodeSendIpv4, b"short") is None
    assert parseNetworkEvent(tcpIpGuid, opcodeSendIpv6, b"short" * 4) is None
    assert parseNetworkEvent(tcpIpGuid, opcodeSendIpv4, packIpv4(1, 0, "1.1.1.1", 80)) is None
    assert parseNetworkEvent(tcpIpGuid, opcodeSendIpv4, packIpv4(1, 100, "127.0.0.1", 80)) is None
    assert parseNetworkEvent(tcpIpGuid, opcodeRecvIpv6, packIpv6(1, 100, "::1", 80)) is None


def testTrafficAggregatorComputesKbpsAndResetsWindow() -> None:
    calls: list[int] = []
    names = {
        10: "firefox.exe",
        11: "firefox.exe",
        20: psutil.AccessDenied(20),
        21: psutil.NoSuchProcess(21),
    }

    def lookupName(pid: int) -> str:
        calls.append(pid)
        value = names[pid]
        if isinstance(value, Exception):
            raise value
        return value

    aggregator = TrafficAggregator(processNameProvider=lookupName)
    e1 = parseNetworkEvent(tcpIpGuid, opcodeRecvIpv4, packIpv4(10, 12500, "1.1.1.1", 443))
    e2 = parseNetworkEvent(tcpIpGuid, opcodeSendIpv4, packIpv4(11, 2500, "1.1.1.1", 443))
    e3 = parseNetworkEvent(udpIpGuid, opcodeRecvIpv4, packIpv4(4, 1000, "8.8.8.8", 53))
    e4 = parseNetworkEvent(tcpIpGuid, opcodeRecvIpv4, packIpv4(20, 500, "9.9.9.9", 443))
    e5 = parseNetworkEvent(tcpIpGuid, opcodeRecvIpv4, packIpv4(21, 250, "9.9.9.10", 443))
    for ev in (e1, e2, e3, e4, e5):
        assert ev is not None
        aggregator.record(ev)

    samples = aggregator.flush(1.0)
    assert samples[0].programName == "firefox.exe"
    assert samples[0].receivingKbps == 100.0
    assert samples[0].sendingKbps == 20.0

    byIp = {s.remoteIp: s.programName for s in samples}
    assert byIp["8.8.8.8"] == "System"
    assert byIp["9.9.9.9"] == "Unknown"
    assert byIp["9.9.9.10"] == "Unknown"

    # Second flush with no new events returns empty list.
    assert aggregator.flush(1.0) == []

    # PID 10 was cached so recording again does not re-query lookupName.
    aggregator.record(e1)
    aggregator.flush(1.0)
    assert calls.count(10) == 1
