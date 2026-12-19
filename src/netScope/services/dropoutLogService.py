"""Save dropouts to one CSV file, netScope-dropouts.csv.

Each dropout gives two rows, always added at the end of the file (never edited):
- a "Started" row as soon as the dropout starts (start time only), and
- an "Ended" row when it is over, with start, end, duration and router info.
So even if the app or the PC stops during a dropout, its start is already saved.

One file for all days (not one per day): dropouts are few, so the whole
history fits in one easy-to-read list, and a dropout that goes past midnight
is not split between two files.
"""

from __future__ import annotations

from pathlib import Path

from netScope import appConfig
from netScope.models.dropout import Dropout
from netScope.services.csvAppender import CsvAppender
from netScope.services.measurementLogService import formatTimestamp

dropoutColumns = ("Event", "Start Time", "End Time", "Duration (s)", "Router Answering", "Note")
eventStarted = "Started"
eventEnded = "Ended"
stoppedNote = "App stopped during dropout"


def dropoutToRow(dropout: Dropout) -> list[str]:
    """A "Started" row while the dropout has no end yet, otherwise an "Ended" row."""
    if dropout.end is None:
        return [eventStarted, formatTimestamp(dropout.start), "", "", "", ""]
    duration = dropout.durationSeconds
    return [
        eventEnded,
        formatTimestamp(dropout.start),
        formatTimestamp(dropout.end),
        "" if duration is None else f"{duration:.1f}",
        dropout.routerAnswering,
        stoppedNote if dropout.endedByStop else "",
    ]


class DropoutLog:
    """Writes dropout rows to netScope-dropouts.csv in folder."""

    def __init__(self, folder: Path, appender: CsvAppender | None = None) -> None:
        self.folder = Path(folder)  # can be changed later (Settings menu)
        self._appender = appender or CsvAppender(dropoutColumns)

    @property
    def filePath(self) -> Path:
        return self.folder / appConfig.dropoutsLogFileName

    def writeDropout(self, dropout: Dropout) -> bool:
        """Add one row: "Started" if the dropout has no end yet, "Ended" if it has.

        Returns False if it could not be written yet (it is kept and tried again).
        """
        return self._appender.append(self.filePath, [dropoutToRow(dropout)])

    def flush(self) -> bool:
        return self._appender.flushPending()
