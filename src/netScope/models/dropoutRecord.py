"""Plain data for the dropout history read back from the log file - no Qt."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class DropoutRecord:
    """One dropout as saved in netScope-dropouts.csv.

    end and durationSeconds are None when no "Ended" row was found (the dropout
    is still going on, or the app or PC stopped before it ended).
    """

    start: datetime
    end: datetime | None = None
    durationSeconds: float | None = None
    routerAnswering: str = ""
    note: str = ""
    networkName: str = ""  # "" for older rows saved before the Network column existed

    @property
    def isFinished(self) -> bool:
        return self.end is not None


@dataclass(frozen=True, slots=True)
class DropoutSummary:
    """Totals for a list of dropouts."""

    count: int = 0
    totalSeconds: float = 0.0
    routerAnsweredCount: int = 0  # router OK: the problem was past it (Starlink / internet side)
    routerDownCount: int = 0  # router not answering: PC / Wi-Fi / cable side
    unfinishedCount: int = 0
