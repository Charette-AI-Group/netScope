"""Plain data for network traffic measurement - no Qt."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class AdapterInfo:
    """One network adapter of this PC."""

    name: str
    isUp: bool
    speedMbps: int | None
    ipv4Address: str | None


@dataclass(frozen=True, slots=True)
class TrafficSample:
    """Traffic of one adapter over the time since the previous sample.

    Rates are in kilobits per second (Kbps), like Windows Task Manager.
    The session values count from the start of sampling (or the last reset).
    """

    timestamp: datetime
    adapterName: str
    receiveKbps: float
    sendKbps: float
    sessionReceivedBytes: int
    sessionSentBytes: int
    peakReceiveKbps: float
    peakSendKbps: float
