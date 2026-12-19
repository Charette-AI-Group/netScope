"""Read the dropout history back from netScope-dropouts.csv.

The file has a "Started" row when a dropout starts and an "Ended" row when it
ends (see dropoutLogService). Here each Started row is joined with its Ended
row (same Start Time) into one DropoutRecord. A Started row with no Ended row
is kept as an unfinished record.
"""

from __future__ import annotations

import csv
import logging
from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from netScope import appConfig
from netScope.models.dropoutRecord import DropoutRecord, DropoutSummary
from netScope.services import logFolderService
from netScope.services.dropoutLogService import (
    eventEnded,
    eventStarted,
    networkColumn,
)
from netScope.services.measurementLogService import formatTimestamp

logger = logging.getLogger(__name__)

noEndNote = "No end recorded"
inProgressNote = "In progress"

rangeToday = "Today"
rangeLast7Days = "Last 7 Days"
rangeAllTime = "All Time"
timeRanges = (rangeToday, rangeLast7Days, rangeAllTime)

_timestampFormats = ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S")


class MalformedRowError(ValueError):
    """A row that cannot be understood; it is skipped."""


def dropoutsFilePath(folder: Path) -> Path:
    return Path(folder) / appConfig.dropoutsLogFileName


def parseTimestamp(text: str) -> datetime:
    """Read a time as written in the logs, like 2026-12-17 08:09:18.123 (local time)."""
    for pattern in _timestampFormats:
        try:
            return datetime.strptime(text.strip(), pattern)
        except ValueError:
            continue
    raise MalformedRowError(f"bad time {text!r}")


def readDropouts(
    folder: Path | None = None,
    activeStart: datetime | None = None,
    newestFirst: bool = True,
) -> list[DropoutRecord]:
    """All dropouts in the folder's dropouts file. A missing file gives an empty list.

    activeStart is the start of the dropout going on right now (if any); its
    unfinished record is marked "In progress" instead of "No end recorded".
    Other read problems (for example no permission) raise OSError for the caller.
    """
    path = dropoutsFilePath(folder if folder is not None else logFolderService.loadLogFolder())
    try:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            records = _pairRows(csv.DictReader(handle), path, activeStart)
    except FileNotFoundError:
        return []
    records.sort(key=lambda record: record.start, reverse=newestFirst)
    return records


def _pairRows(
    rows: Iterable[dict[str, str | None]], path: Path, activeStart: datetime | None
) -> list[DropoutRecord]:
    records: list[DropoutRecord] = []
    openStarts: dict[str, int] = {}  # Start Time text -> index in records
    for lineNumber, row in enumerate(rows, start=2):
        try:
            event, startKey, record = _readRow(row)
        except MalformedRowError as error:
            logger.warning("Skipping line %s of %s: %s", lineNumber, path, error)
            continue
        if event == eventStarted:
            openStarts[startKey] = len(records)
            records.append(record)
        elif startKey in openStarts:
            index = openStarts.pop(startKey)
            started = records[index]
            # Keep the network from the Started row if the Ended row has none.
            if not record.networkName and started.networkName:
                record = replace(record, networkName=started.networkName)
            records[index] = record
        else:
            records.append(record)
    activeKey = formatTimestamp(activeStart) if activeStart is not None else None
    for startKey, index in openStarts.items():
        note = inProgressNote if startKey == activeKey else noEndNote
        records[index] = DropoutRecord(
            start=records[index].start, note=note, networkName=records[index].networkName
        )
    return records


def _readRow(row: dict[str, str | None]) -> tuple[str, str, DropoutRecord]:
    """(event, start time text, record) for one CSV row, or MalformedRowError."""
    startKey = _cell(row, "Start Time")
    if not startKey:
        raise MalformedRowError("no Start Time")
    start = parseTimestamp(startKey)
    endText = _cell(row, "End Time")
    # Older files had no Event column: every row there is a finished dropout.
    event = _cell(row, "Event") or (eventEnded if endText else "")
    if event == eventStarted:
        started = DropoutRecord(start=start, note=noEndNote, networkName=_network(row))
        return event, startKey, started
    if event != eventEnded:
        raise MalformedRowError(f"unknown event {event!r}")
    if not endText:
        raise MalformedRowError("Ended row without End Time")
    end = parseTimestamp(endText)
    durationText = _cell(row, "Duration (s)")
    try:
        duration = float(durationText) if durationText else (end - start).total_seconds()
    except ValueError as error:
        raise MalformedRowError(f"bad duration {durationText!r}") from error
    record = DropoutRecord(
        start=start,
        end=end,
        durationSeconds=duration,
        routerAnswering=_cell(row, "Router Answering"),
        note=_cell(row, "Note"),
        networkName=_network(row),
    )
    return event, startKey, record


def _network(row: dict[str, str | None]) -> str:
    """The Network cell. Older files have no Network column: then ""."""
    return _cell(row, networkColumn)


def _cell(row: dict[str, str | None], column: str) -> str:
    value = row.get(column)
    return value.strip() if isinstance(value, str) else ""


def filterByRange(
    records: Sequence[DropoutRecord], rangeName: str, now: datetime | None = None
) -> list[DropoutRecord]:
    """Keep the dropouts that started in the range: Today, Last 7 Days or All Time."""
    if rangeName == rangeAllTime:
        return list(records)
    current = now or datetime.now()
    if rangeName == rangeToday:
        since = current.replace(hour=0, minute=0, second=0, microsecond=0)
    elif rangeName == rangeLast7Days:
        since = current - timedelta(days=7)
    else:
        raise ValueError(f"unknown time range {rangeName!r}")
    return [record for record in records if record.start >= since]


def summarize(records: Sequence[DropoutRecord]) -> DropoutSummary:
    return DropoutSummary(
        count=len(records),
        totalSeconds=sum(r.durationSeconds for r in records if r.durationSeconds is not None),
        routerAnsweredCount=sum(1 for r in records if r.routerAnswering == "Yes"),
        routerDownCount=sum(1 for r in records if r.routerAnswering == "No"),
        unfinishedCount=sum(1 for r in records if not r.isFinished),
    )
