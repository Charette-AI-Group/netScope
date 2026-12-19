"""Plain data for an internet dropout - no Qt."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

dropoutStarted = "started"
dropoutEnded = "ended"


@dataclass(frozen=True, slots=True)
class Dropout:
    """One period when the internet was down.

    start is the time of the first failed round. end is the time of the first
    round where the internet answered again (or when the app stopped, then
    endedByStop is True). end is None while the dropout is still going on.
    The router counts tell if the router kept answering during the dropout.
    """

    start: datetime
    end: datetime | None = None
    failedRounds: int = 0
    routerOkRounds: int = 0
    routerKnownRounds: int = 0
    endedByStop: bool = False
    # The network in use just before the dropout, for example "NemoStarlink" or "Ethernet".
    networkName: str = ""

    @property
    def durationSeconds(self) -> float | None:
        if self.end is None:
            return None
        return (self.end - self.start).total_seconds()

    @property
    def routerAnswering(self) -> str:
        """Yes = router answered every time (problem is past the router, e.g. Starlink),
        No = router never answered (problem is on the PC / Wi-Fi / cable side),
        Partly = some of each, Unknown = the router was not tested."""
        if self.routerKnownRounds == 0:
            return "Unknown"
        if self.routerOkRounds == self.routerKnownRounds:
            return "Yes"
        if self.routerOkRounds == 0:
            return "No"
        return "Partly"


@dataclass(frozen=True, slots=True)
class DropoutEvent:
    """Something that just happened: kind is dropoutStarted or dropoutEnded."""

    kind: str
    dropout: Dropout
