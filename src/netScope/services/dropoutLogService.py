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

import csv
import io
import logging
import os
from pathlib import Path

from netScope import appConfig
from netScope.models.dropout import Dropout
from netScope.services.csvAppender import CsvAppender
from netScope.services.measurementLogService import formatTimestamp

logger = logging.getLogger(__name__)


def upgradeDropoutsHeader(path: Path) -> bool:
    """Add the Network column to an older dropouts file, keeping every saved row.

    Older files end with "Note". The header gets ",Network" and each older row an
    empty Network cell. The new file is written beside the old one and swapped in,
    so a failure (for example the file is open in Excel) leaves the old file as it
    was. Returns False when the file could not be read or replaced yet.
    """
    path = Path(path)
    try:
        if not path.exists() or path.stat().st_size == 0:
            return True
        with path.open(newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.reader(handle))
    except OSError as error:
        logger.warning("Could not read %s to add the Network column: %s", path, error)
        return False
    header = [name.strip() for name in rows[0]] if rows else []
    if not header or networkColumn in header or "Note" not in header:
        return True
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([*rows[0], networkColumn])
    for row in rows[1:]:
        # A row already written with a Network value keeps it.
        if len(row) > len(header):
            writer.writerow(row)  # already has a Network value: keep it
        else:
            writer.writerow([*row, *[""] * (len(header) - len(row)), ""])
    tempPath = path.with_name(path.name + ".upgrade")
    try:
        tempPath.write_text(buffer.getvalue(), encoding="utf-8-sig", newline="")
        os.replace(tempPath, path)
    except OSError as error:
        logger.warning("Could not add the Network column to %s (will try again): %s", path, error)
        try:
            tempPath.unlink(missing_ok=True)
        except OSError:
            pass
        return False
    logger.info("Added the Network column to %s", path)
    return True

networkColumn = "Network"
dropoutColumns = (
    "Event",
    "Start Time",
    "End Time",
    "Duration (s)",
    "Router Answering",
    "Note",
    networkColumn,
)
eventStarted = "Started"
eventEnded = "Ended"
stoppedNote = "App stopped during dropout"


def dropoutToRow(dropout: Dropout) -> list[str]:
    """A "Started" row while the dropout has no end yet, otherwise an "Ended" row."""
    if dropout.end is None:
        return [eventStarted, formatTimestamp(dropout.start), "", "", "", "", dropout.networkName]
    duration = dropout.durationSeconds
    return [
        eventEnded,
        formatTimestamp(dropout.start),
        formatTimestamp(dropout.end),
        "" if duration is None else f"{duration:.1f}",
        dropout.routerAnswering,
        stoppedNote if dropout.endedByStop else "",
        dropout.networkName,
    ]


class DropoutLog:
    """Writes dropout rows to netScope-dropouts.csv in folder."""

    def __init__(self, folder: Path, appender: CsvAppender | None = None) -> None:
        self.folder = Path(folder)  # can be changed later (Settings menu)
        self._appender = appender or CsvAppender(dropoutColumns)
        self._upgradedPaths: set[Path] = set()

    @property
    def filePath(self) -> Path:
        return self.folder / appConfig.dropoutsLogFileName

    def writeDropout(self, dropout: Dropout) -> bool:
        """Add one row: "Started" if the dropout has no end yet, "Ended" if it has.

        Returns False if it could not be written yet (it is kept and tried again).
        """
        path = self.filePath
        row = dropoutToRow(dropout)
        if not self._prepareFile(path):
            self._appender.queue(path, [row])
            return False
        written = self._appender.append(path, [row])
        self._forgetIfChanged(path)
        return written

    def flush(self) -> bool:
        path = self.filePath
        if not self._prepareFile(path):
            return False
        flushed = self._appender.flushPending()
        self._forgetIfChanged(path)
        return flushed

    def _prepareFile(self, path: Path) -> bool:
        """Make sure an older file has the Network column before new rows go in."""
        if path in self._upgradedPaths:
            return True
        if not upgradeDropoutsHeader(path):
            return False
        if path.exists():
            self._upgradedPaths.add(path)
        return True

    def _forgetIfChanged(self, path: Path) -> None:
        # If the file was deleted, the next one is new and already has the new header.
        if not path.exists():
            self._upgradedPaths.discard(path)
