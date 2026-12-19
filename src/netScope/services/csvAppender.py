"""Add rows to CSV files that open cleanly in Excel, without losing rows.

- Files are UTF-8 with a BOM (a hidden mark Excel looks for), comma separated.
- The header row is written when a file is new.
- Each call opens the file, adds the rows and closes it, so the rows are on
  disk right away - nothing is lost if the app closes or crashes.
- If a file cannot be written (for example it is open in Excel, which locks
  it), the rows are kept in memory and written on the next try.
"""

from __future__ import annotations

import csv
import logging
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import IO, Any

logger = logging.getLogger(__name__)

# Safety limit for rows kept in memory while a file cannot be written
# (about one day of 3 rows per second).
maxPendingRows = 300_000

Opener = Callable[..., IO[Any]]


class CsvAppender:
    """Appends rows under one fixed header to any number of CSV files."""

    def __init__(self, header: Sequence[str], opener: Opener = open) -> None:
        self.header = tuple(header)
        self._opener = opener
        self._pending: dict[Path, list[list[str]]] = {}

    @property
    def pendingRowCount(self) -> int:
        """Rows waiting in memory because their file could not be written yet."""
        return sum(len(rows) for rows in self._pending.values())

    def queue(self, path: Path, rows: Iterable[Sequence[str]]) -> None:
        """Remember rows for a file; they are written by flushPending()."""
        waiting = self._pending.setdefault(Path(path), [])
        waiting.extend(list(row) for row in rows)
        extra = self.pendingRowCount - maxPendingRows
        if extra > 0:
            del waiting[:extra]
            logger.warning("Too many unwritten log rows; dropped the %s oldest", extra)

    def append(self, path: Path, rows: Iterable[Sequence[str]]) -> bool:
        """Add rows to a file now. Returns False if some rows are still waiting."""
        self.queue(path, rows)
        return self.flushPending()

    def flushPending(self) -> bool:
        """Try to write every waiting row. Returns True when nothing is left waiting."""
        for path in list(self._pending):
            if self._writeRows(path, self._pending[path]):
                del self._pending[path]
        return not self._pending

    def _writeRows(self, path: Path, rows: list[list[str]]) -> bool:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            isNew = not path.exists() or path.stat().st_size == 0
            with self._opener(path, "a", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                if isNew:
                    writer.writerow(self.header)
                writer.writerows(rows)
        except OSError as error:
            logger.warning("Could not write to %s (will try again): %s", path, error)
            return False
        return True
