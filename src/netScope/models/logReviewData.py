"""Plain data structures for the Logs Review tab — no Qt imports."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class LogFileItem:
    """One selectable daily CSV log file in the Logs Review list."""

    path: Path
    label: str
    sizeBytes: int
    isExternal: bool = False


@dataclass(slots=True)
class TargetSeries:
    """Chronological ping measurements for one target across one or more log files.

    Failed pings and large gaps between sessions are stored as NaN so the chart
    breaks the line there instead of drawing a bridge across missing hours.
    """

    name: str
    timestamps: list[float] = field(default_factory=list)
    valuesMs: list[float] = field(default_factory=list)
    okCount: int = 0
    failCount: int = 0
    avgMs: float | None = None


@dataclass(frozen=True, slots=True)
class LogDropoutBand:
    """One dropout interval overlapping the loaded log files."""

    startTs: float
    endTs: float
    networkName: str = ""
    routerAnswering: str = ""


@dataclass(slots=True)
class LogReviewData:
    """All curves and dropout bands loaded from one or more daily CSV log files."""

    filePaths: list[Path] = field(default_factory=list)
    series: dict[str, TargetSeries] = field(default_factory=dict)
    dropoutBands: list[LogDropoutBand] = field(default_factory=list)
    startTs: float | None = None
    endTs: float | None = None
    totalRows: int = 0
