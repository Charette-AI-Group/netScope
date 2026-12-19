"""Tests for reading the dropout history back from netScope-dropouts.csv."""

from __future__ import annotations

from datetime import datetime, timedelta

from netScope.models.dropout import Dropout
from netScope.models.dropoutRecord import DropoutRecord
from netScope.services import dropoutHistoryService as history
from netScope.services.dropoutLogService import DropoutLog, dropoutColumns

first = datetime(2026, 12, 17, 8, 0, 1)
second = datetime(2026, 12, 17, 9, 30, 0)


def writeDropouts(folder, *dropouts: Dropout) -> None:
    log = DropoutLog(folder)
    for dropout in dropouts:
        log.writeDropout(dropout)


def finished(start: datetime, seconds: float, routerOk: bool = True, stopped=False) -> Dropout:
    known = 2
    return Dropout(
        start, start + timedelta(seconds=seconds), 2, known if routerOk else 0, known, stopped
    )


def testAMissingFileGivesAnEmptyList(tmp_path) -> None:
    assert history.readDropouts(tmp_path) == []


def testStartedAndEndedRowsBecomeOneRecord(tmp_path) -> None:
    writeDropouts(tmp_path, Dropout(first), finished(first, 3.0))

    records = history.readDropouts(tmp_path)

    assert records == [
        DropoutRecord(first, first + timedelta(seconds=3), 3.0, "Yes", ""),
    ]
    assert records[0].isFinished


def testAStartedRowWithoutAnEndIsKeptAsUnfinished(tmp_path) -> None:
    writeDropouts(tmp_path, Dropout(first))

    (record,) = history.readDropouts(tmp_path)

    assert record.end is None and record.durationSeconds is None
    assert record.note == history.noEndNote
    assert not record.isFinished


def testTheActiveDropoutIsInProgress(tmp_path) -> None:
    writeDropouts(tmp_path, Dropout(first), finished(first, 2), Dropout(second))

    records = history.readDropouts(tmp_path, activeStart=second.astimezone())

    assert records[0].start == second and records[0].note == history.inProgressNote
    assert records[1].note == ""


def testNewestComesFirstByDefault(tmp_path) -> None:
    writeDropouts(
        tmp_path, Dropout(first), finished(first, 2), Dropout(second), finished(second, 5)
    )

    assert [r.start for r in history.readDropouts(tmp_path)] == [second, first]
    assert [r.start for r in history.readDropouts(tmp_path, newestFirst=False)] == [first, second]


def testAStoppedDropoutKeepsItsNote(tmp_path) -> None:
    writeDropouts(tmp_path, Dropout(first), finished(first, 9, routerOk=False, stopped=True))

    (record,) = history.readDropouts(tmp_path)

    assert record.routerAnswering == "No"
    assert record.note == "App stopped during dropout"


def testBadRowsAreSkippedAndTheRestIsRead(tmp_path, caplog) -> None:
    writeDropouts(tmp_path, Dropout(first), finished(first, 3))
    path = history.dropoutsFilePath(tmp_path)
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write("Ended,not a time,2026-12-17 08:00:04.000,3.0,Yes,\n")
        handle.write("Ended,2026-12-17 10:00:00.000,,,Yes,\n")
        handle.write("Ended,2026-12-17 10:00:00.000,2026-12-17 10:00:05.000,abc,Yes,\n")
        handle.write("Weird,2026-12-17 10:00:00.000,,,,\n")
        handle.write(",,,,,\n")
        handle.write("Ended,2026-12-17 11:00:00.000,2026-12-17 11:00:02.000,,No,\n")

    records = history.readDropouts(tmp_path)

    assert [r.start.hour for r in records] == [11, 8]
    assert records[0].durationSeconds == 2.0  # worked out from the times
    assert "Skipping line" in caplog.text


def testAnOlderFileWithoutTheEventColumnStillReads(tmp_path) -> None:
    path = history.dropoutsFilePath(tmp_path)
    path.write_text(
        "Start Time,End Time,Duration (s),Router Answering,Note\n"
        "2026-12-17 08:00:01.000,2026-12-17 08:00:04.000,3.0,Yes,\n",
        encoding="utf-8-sig",
    )

    (record,) = history.readDropouts(tmp_path)

    assert record.durationSeconds == 3.0 and record.routerAnswering == "Yes"


def testTheHeaderIsTheOneTheLogWrites() -> None:
    assert dropoutColumns[0] == "Event"


def testRangeFilters() -> None:
    now = datetime(2026, 12, 17, 12, 0, 0)
    records = [
        DropoutRecord(datetime(2026, 12, 17, 0, 0, 1)),
        DropoutRecord(datetime(2026, 12, 16, 23, 59, 59)),
        DropoutRecord(datetime(2026, 12, 10, 12, 0, 1)),
        DropoutRecord(datetime(2026, 11, 1)),
    ]

    assert len(history.filterByRange(records, history.rangeToday, now)) == 1
    assert len(history.filterByRange(records, history.rangeLast7Days, now)) == 3
    assert len(history.filterByRange(records, history.rangeAllTime, now)) == 4


def testAnUnknownRangeIsAnError() -> None:
    try:
        history.filterByRange([], "Next Week")
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def testSummaryCountsAndTotals() -> None:
    records = [
        DropoutRecord(first, first, 3.5, "Yes"),
        DropoutRecord(first, first, 10.0, "No"),
        DropoutRecord(first, first, 1.0, "Partly"),
        DropoutRecord(first, note=history.noEndNote),
    ]

    summary = history.summarize(records)

    assert summary.count == 4
    assert summary.totalSeconds == 14.5
    assert summary.routerAnsweredCount == 1
    assert summary.routerDownCount == 1
    assert summary.unfinishedCount == 1


def testAnEmptySummary() -> None:
    summary = history.summarize([])

    assert summary.count == 0 and summary.totalSeconds == 0
