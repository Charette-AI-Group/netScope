"""Measure how much data goes in and out of a network adapter.

Uses psutil, which reads the counters Windows keeps for each adapter. No
Administrator rights are needed.
"""

from __future__ import annotations

import logging
import socket
import time
from collections.abc import Callable
from datetime import datetime

import psutil

from netScope.models.trafficSample import AdapterInfo, TrafficSample
from netScope.services.pingService import localNow

logger = logging.getLogger(__name__)

autoAdapter = "auto"
loopbackPrefix = "127."
linkLocalPrefix = "169.254."
# Names that usually mean a virtual adapter (VMware, Hyper-V, VirtualBox...).
virtualNameParts = ("vmware", "virtual", "vethernet", "hyper-v", "virtualbox", "loopback", "tap")

# Bytes received and sent by an adapter since it started, or None if it is gone.
Counters = tuple[int, int]
CountersProvider = Callable[[str], Counters | None]
Clock = Callable[[], float]
TimeSource = Callable[[], datetime]


def _ipv4Of(addresses: list) -> str | None:
    for address in addresses:
        if address.family == socket.AF_INET:
            return str(address.address)
    return None


def isLoopback(name: str, ipv4Address: str | None) -> bool:
    return "loopback" in name.lower() or (ipv4Address or "").startswith(loopbackPrefix)


def listAdapters() -> list[AdapterInfo]:
    """All adapters except the loopback ones, in the order Windows gives them."""
    try:
        stats = psutil.net_if_stats()
        addresses = psutil.net_if_addrs()
    except Exception as error:  # noqa: BLE001 - no adapters is the honest answer
        logger.warning("Could not list the network adapters: %s", error)
        return []
    adapters = []
    for name, stat in stats.items():
        ipv4 = _ipv4Of(addresses.get(name, []))
        if isLoopback(name, ipv4):
            continue
        adapters.append(
            AdapterInfo(
                name=name,
                isUp=bool(stat.isup),
                speedMbps=int(stat.speed) if stat.speed else None,
                ipv4Address=ipv4,
            )
        )
    return adapters


def readCounters(adapterName: str) -> Counters | None:
    """Bytes received and sent by one adapter, or None if it cannot be read."""
    try:
        counters = psutil.net_io_counters(pernic=True).get(adapterName)
    except Exception as error:  # noqa: BLE001
        logger.warning("Could not read the counters of %s: %s", adapterName, error)
        return None
    if counters is None:
        return None
    return int(counters.bytes_recv), int(counters.bytes_sent)


def _totalBytes(adapterName: str) -> int:
    counters = readCounters(adapterName)
    return 0 if counters is None else counters[0] + counters[1]


def _isVirtual(name: str) -> bool:
    lowered = name.lower()
    return any(part in lowered for part in virtualNameParts)


def pickDefaultAdapter(
    adapters: list[AdapterInfo] | None = None,
    totalBytes: Callable[[str], int] = _totalBytes,
) -> str | None:
    """The adapter most likely carrying the internet traffic, or None.

    Candidates are up, not loopback, and have a real IPv4 address (not a
    169.254.x.x "no network" address). Among them, the one that has moved the
    most data wins; a tie goes to a physical adapter, then to Wi-Fi/Ethernet.
    """
    candidates = [
        a
        for a in (listAdapters() if adapters is None else adapters)
        if a.isUp
        and not isLoopback(a.name, a.ipv4Address)
        and a.ipv4Address
        and not a.ipv4Address.startswith(linkLocalPrefix)
    ]
    if not candidates:
        return None

    def rank(adapter: AdapterInfo) -> tuple[int, int, int]:
        lowered = adapter.name.lower()
        familiar = lowered.startswith(("wi-fi", "wifi", "ethernet", "wlan"))
        return (
            totalBytes(adapter.name),
            0 if _isVirtual(adapter.name) else 1,
            1 if familiar else 0,
        )

    return max(candidates, key=rank).name


def kbps(deltaBytes: int, elapsedSeconds: float) -> float:
    """Kilobits per second, like Windows Task Manager. Negative changes count as 0."""
    if deltaBytes <= 0 or elapsedSeconds <= 0:
        return 0.0
    return deltaBytes * 8.0 / (elapsedSeconds * 1000.0)


class TrafficSampler:
    """Turns the adapter's byte counters into a TrafficSample each time sample() is called."""

    def __init__(
        self,
        adapterName: str = autoAdapter,
        countersProvider: CountersProvider | None = None,
        clock: Clock | None = None,
        timeSource: TimeSource | None = None,
        adapterPicker: Callable[[], str | None] | None = None,
    ) -> None:
        self.adapterName = adapterName
        self._counters = countersProvider or readCounters
        self._clock = clock or time.monotonic
        self._timeSource = timeSource or localNow
        self._picker = adapterPicker or pickDefaultAdapter
        self.reset()

    @property
    def resolvedAdapter(self) -> str | None:
        """The adapter being measured ("auto" replaced by the real name), if known."""
        return self._resolved

    def reset(self) -> None:
        """Forget the baseline, the session totals and the peaks."""
        self._resolved: str | None = None
        self._lastCounters: Counters | None = None
        self._lastTime = 0.0
        self._received = 0
        self._sent = 0
        self._peakReceive = 0.0
        self._peakSend = 0.0

    def setAdapter(self, adapterName: str) -> None:
        """Measure another adapter (or "auto"), starting a fresh session."""
        self.adapterName = adapterName
        self.reset()

    def _resolve(self) -> str | None:
        if self.adapterName != autoAdapter:
            return self.adapterName
        if self._resolved is None:
            self._resolved = self._picker()
        return self._resolved

    def sample(self) -> TrafficSample | None:
        """One measurement, or None when there is no adapter or it cannot be read.

        The first call (and the first after the adapter disappears) only sets
        the starting point, so it reports 0 Kbps.
        """
        adapter = self._resolve()
        if adapter is None:
            return None
        counters = self._counters(adapter)
        if counters is None:
            # Gone or unreadable: forget the baseline so it starts clean when back.
            self._lastCounters = None
            if self.adapterName == autoAdapter:
                self._resolved = None
            return None
        now = self._clock()
        receiveKbps = sendKbps = 0.0
        if self._lastCounters is not None:
            elapsed = now - self._lastTime
            deltaReceive = counters[0] - self._lastCounters[0]
            deltaSend = counters[1] - self._lastCounters[1]
            receiveKbps = kbps(deltaReceive, elapsed)
            sendKbps = kbps(deltaSend, elapsed)
            self._received += max(0, deltaReceive)
            self._sent += max(0, deltaSend)
        self._lastCounters = counters
        self._lastTime = now
        self._peakReceive = max(self._peakReceive, receiveKbps)
        self._peakSend = max(self._peakSend, sendKbps)
        return TrafficSample(
            timestamp=self._timeSource(),
            adapterName=adapter,
            receiveKbps=receiveKbps,
            sendKbps=sendKbps,
            sessionReceivedBytes=self._received,
            sessionSentBytes=self._sent,
            peakReceiveKbps=self._peakReceive,
            peakSendKbps=self._peakSend,
        )
