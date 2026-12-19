"""Plain data for one connection test (a "probe") - no Qt."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ProbeTarget:
    """Something to ping: a name people read and an address or host name."""

    name: str
    address: str


@dataclass(frozen=True, slots=True)
class ProbeResult:
    """What happened when one target was pinged once.

    roundTripMs is None when the ping failed; errorText then says why.
    """

    timestamp: datetime
    targetName: str
    targetAddress: str
    success: bool
    roundTripMs: float | None = None
    errorText: str | None = None
