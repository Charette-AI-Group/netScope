"""Save every probe result to one CSV file per day, e.g. netScope-2026-12-17.csv.

The day comes from each result's own (local) time, so after midnight the rows
go to the new day's file by themselves.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path

from netScope import appConfig
from netScope.models.probeResult import ProbeResult
from netScope.services.csvAppender import CsvAppender

measurementColumns = ("Date Time", "Target", "Address", "Status", "Ping (ms)", "Error")
statusOk = "OK"
statusFailed = "Failed"


def formatTimestamp(timestamp: datetime) -> str:
    """Local time like 2026-12-17 08:09:18.123 - Excel reads this as a date and time."""
    return timestamp.strftime("%Y-%m-%d %H:%M:%S") + f".{timestamp.microsecond // 1000:03d}"


def measurementFileName(day: date) -> str:
    return f"{appConfig.logFilePrefix}-{day.isoformat()}.csv"


def resultToRow(result: ProbeResult) -> list[str]:
    roundTrip = "" if result.roundTripMs is None else f"{result.roundTripMs:g}"
    return [
        formatTimestamp(result.timestamp),
        result.targetName,
        result.targetAddress,
        statusOk if result.success else statusFailed,
        roundTrip,
        result.errorText or "",
    ]


class MeasurementLog:
    """Writes probe results to the daily CSV files in folder."""

    def __init__(self, folder: Path, appender: CsvAppender | None = None) -> None:
        self.folder = Path(folder)  # can be changed later (Settings menu)
        self._appender = appender or CsvAppender(measurementColumns)

    @property
    def pendingRowCount(self) -> int:
        return self._appender.pendingRowCount

    def filePathFor(self, day: date) -> Path:
        return self.folder / measurementFileName(day)

    def writeRound(self, results: Iterable[ProbeResult]) -> bool:
        """Add one round of results. Returns False if some rows could not be written yet."""
        for result in results:
            self._appender.queue(self.filePathFor(result.timestamp.date()), [resultToRow(result)])
        return self._appender.flushPending()

    def flush(self) -> bool:
        return self._appender.flushPending()
