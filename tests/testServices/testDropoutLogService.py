"""Tests for the dropouts CSV file."""

from __future__ import annotations

from datetime import datetime

from logTestHelpers import readCsv

from netScope.models.dropout import Dropout
from netScope.services.dropoutLogService import (
    DropoutLog,
    dropoutColumns,
    eventEnded,
    eventStarted,
    stoppedNote,
)

start = datetime(2026, 12, 17, 23, 59, 58)


def testAStartedDropoutIsAStartedRow(tmp_path) -> None:
    assert DropoutLog(tmp_path).writeDropout(Dropout(start, None, 2, 2, 2)) is True

    rows = readCsv(tmp_path / "netScope-dropouts.csv")
    assert rows[0] == list(dropoutColumns)
    assert rows[1] == [eventStarted, "2026-12-17 23:59:58.000", "", "", "", "", ""]


def testAFinishedDropoutIsAnEndedRow(tmp_path) -> None:
    dropout = Dropout(start, datetime(2026, 12, 18, 0, 0, 4, 500000), 6, 6, 6)

    DropoutLog(tmp_path).writeDropout(dropout)

    rows = readCsv(tmp_path / "netScope-dropouts.csv")
    assert rows[1] == [
        eventEnded,
        "2026-12-17 23:59:58.000",
        "2026-12-18 00:00:04.500",
        "6.5",
        "Yes",
        "",
        "",
    ]


def testAllRowsGoInTheSameFile(tmp_path) -> None:
    log = DropoutLog(tmp_path)

    log.writeDropout(Dropout(start, None, 2, 0, 2))
    log.writeDropout(Dropout(start, datetime(2026, 12, 18, 0, 0, 1), 2, 0, 2))
    log.writeDropout(Dropout(datetime(2026, 12, 19, 9, 0), datetime(2026, 12, 19, 9, 1), 2, 0, 2))

    rows = readCsv(tmp_path / "netScope-dropouts.csv")
    assert [row[0] for row in rows[1:]] == [eventStarted, eventEnded, eventEnded]
    assert rows[2][4] == "No"


def testADropoutClosedByStoppingSaysSo(tmp_path) -> None:
    dropout = Dropout(start, datetime(2026, 12, 18, 0, 0, 0), 2, 1, 2, endedByStop=True)

    DropoutLog(tmp_path).writeDropout(dropout)

    row = readCsv(tmp_path / "netScope-dropouts.csv")[1]
    assert row[0] == eventEnded
    assert row[4] == "Partly"
    assert row[5] == stoppedNote
