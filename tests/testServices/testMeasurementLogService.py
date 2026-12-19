"""Tests for the daily measurement CSV files."""

from __future__ import annotations

from datetime import datetime

from logTestHelpers import makeRound, readCsv

from netScope.services.csvAppender import CsvAppender
from netScope.services.measurementLogService import (
    MeasurementLog,
    formatTimestamp,
    measurementColumns,
)

morning = datetime(2026, 12, 17, 8, 9, 18, 123456)


def testRowsGoUnderAHeaderInTodaysFile(tmp_path) -> None:
    log = MeasurementLog(tmp_path)

    assert log.writeRound(makeRound(morning, google=False)) is True

    rows = readCsv(tmp_path / "netScope-2026-12-17.csv")
    assert rows[0] == list(measurementColumns)
    assert rows[1] == ["2026-12-17 08:09:18.123", "Router", "192.168.0.1", "OK", "20", ""]
    assert rows[3] == ["2026-12-17 08:09:18.123", "Google", "8.8.8.8", "Failed", "", "Timed out"]
    assert len(rows) == 4


def testTheFileStartsWithTheExcelUtf8Mark(tmp_path) -> None:
    MeasurementLog(tmp_path).writeRound(makeRound(morning))

    assert (tmp_path / "netScope-2026-12-17.csv").read_bytes().startswith(b"\xef\xbb\xbf")


def testTheHeaderIsWrittenOnlyOnceEvenAfterARestart(tmp_path) -> None:
    MeasurementLog(tmp_path).writeRound(makeRound(morning))
    MeasurementLog(tmp_path).writeRound(makeRound(morning))

    rows = readCsv(tmp_path / "netScope-2026-12-17.csv")
    assert rows.count(list(measurementColumns)) == 1
    assert len(rows) == 7


def testAfterMidnightRowsGoToTheNewDaysFile(tmp_path) -> None:
    log = MeasurementLog(tmp_path)

    log.writeRound(makeRound(datetime(2026, 12, 17, 23, 59, 59)))
    log.writeRound(makeRound(datetime(2026, 12, 18, 0, 0, 0)))

    assert len(readCsv(tmp_path / "netScope-2026-12-17.csv")) == 4
    newDay = readCsv(tmp_path / "netScope-2026-12-18.csv")
    assert newDay[0] == list(measurementColumns)
    assert newDay[1][0] == "2026-12-18 00:00:00.000"


def testAMissingFolderIsCreated(tmp_path) -> None:
    folder = tmp_path / "Documents" / "NetScope"

    MeasurementLog(folder).writeRound(makeRound(morning))

    assert (folder / "netScope-2026-12-17.csv").exists()


def testRowsAreKeptAndWrittenLaterWhenTheFileIsLocked(tmp_path) -> None:
    """Excel locks a CSV it has open; no row may be lost meanwhile."""
    locked = {"on": True}

    def opener(*args, **kwargs):
        if locked["on"]:
            raise PermissionError("file is open in Excel")
        return open(*args, **kwargs)

    log = MeasurementLog(tmp_path, CsvAppender(measurementColumns, opener=opener))
    assert log.writeRound(makeRound(morning)) is False
    assert log.pendingRowCount == 3

    locked["on"] = False
    assert log.writeRound(makeRound(morning)) is True

    assert log.pendingRowCount == 0
    assert len(readCsv(tmp_path / "netScope-2026-12-17.csv")) == 7


def testTimestampsHaveMilliseconds() -> None:
    assert formatTimestamp(datetime(2026, 1, 2, 3, 4, 5, 6000)) == "2026-01-02 03:04:05.006"
