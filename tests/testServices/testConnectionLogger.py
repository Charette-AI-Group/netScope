"""Tests for logging whole rounds: measurements + dropouts + cleanup together."""

from __future__ import annotations

from datetime import datetime

from logTestHelpers import makeRound, readCsv, secondsAfterStart

from netScope.models.dropout import dropoutEnded, dropoutStarted
from netScope.services.connectionLogger import ConnectionLogger
from netScope.services.dropoutLogService import eventEnded, eventStarted, stoppedNote


def testADropoutIsLoggedWhenItStartsAndWhenItEnds(tmp_path) -> None:
    logger = ConnectionLogger(tmp_path, retentionDays=0)
    kinds = []
    for second in range(6):
        down = 1 <= second <= 3
        event = logger.handleRound(
            makeRound(secondsAfterStart(second), cloudflare=not down, google=not down)
        )
        kinds.append(event.kind if event else None)

    assert kinds == [None, None, dropoutStarted, None, dropoutEnded, None]
    assert len(readCsv(tmp_path / "netScope-2026-12-17.csv")) == 1 + 6 * 3
    dropouts = readCsv(tmp_path / "netScope-dropouts.csv")
    assert dropouts[1] == [eventStarted, "2026-12-17 08:00:01.000", "", "", "", "", ""]
    assert dropouts[2][:5] == [
        eventEnded,
        "2026-12-17 08:00:01.000",
        "2026-12-17 08:00:04.000",
        "3.0",
        "Yes",
    ]
    assert len(dropouts) == 3


def testStoppingDuringADropoutWritesAnEndedRow(tmp_path) -> None:
    logger = ConnectionLogger(tmp_path, retentionDays=0)
    logger.handleRound(makeRound(secondsAfterStart(0), cloudflare=False, google=False))
    logger.handleRound(makeRound(secondsAfterStart(1), cloudflare=False, google=False))

    dropout = logger.stop(secondsAfterStart(5))

    assert dropout is not None
    rows = readCsv(tmp_path / "netScope-dropouts.csv")
    assert [row[0] for row in rows[1:]] == [eventStarted, eventEnded]
    assert rows[2][3] == "5.0"
    assert rows[2][5] == stoppedNote


def testNoDropoutFileUntilThereIsADropout(tmp_path) -> None:
    logger = ConnectionLogger(tmp_path, retentionDays=0)
    logger.handleRound(makeRound(secondsAfterStart(0)))

    assert logger.stop(secondsAfterStart(1)) is None
    assert not (tmp_path / "netScope-dropouts.csv").exists()


def testChangingTheFolderSendsNewRowsThere(tmp_path) -> None:
    logger = ConnectionLogger(tmp_path / "first", retentionDays=0)
    logger.handleRound(makeRound(secondsAfterStart(0)))

    logger.setFolder(tmp_path / "second")
    logger.handleRound(makeRound(secondsAfterStart(1)))

    assert len(readCsv(tmp_path / "first" / "netScope-2026-12-17.csv")) == 4
    assert len(readCsv(tmp_path / "second" / "netScope-2026-12-17.csv")) == 4


def testOldFilesAreDeletedOnTheFirstRound(tmp_path) -> None:
    old = tmp_path / "netScope-2026-11-01.csv"
    kept = tmp_path / "netScope-2026-11-17.csv"
    for path in (old, kept):
        path.write_text("x")

    ConnectionLogger(tmp_path, retentionDays=30).handleRound(makeRound(secondsAfterStart(0)))

    assert not old.exists()
    assert kept.exists()


def testOldFilesAreDeletedAgainWhenTheDayChanges(tmp_path) -> None:
    logger = ConnectionLogger(tmp_path, retentionDays=30)
    logger.handleRound(makeRound(datetime(2026, 12, 17, 23, 59, 59)))
    becomesOld = tmp_path / "netScope-2026-11-17.csv"
    becomesOld.write_text("x")
    logger.handleRound(makeRound(datetime(2026, 12, 17, 23, 59, 59, 500000)))
    assert becomesOld.exists()  # same day: no second cleanup

    logger.handleRound(makeRound(datetime(2026, 12, 18, 0, 0, 0)))

    assert not becomesOld.exists()
    assert (tmp_path / "netScope-2026-12-17.csv").exists()


def testRetentionDaysComeFromTheSettings(tmp_path) -> None:
    from netScope.services import logRetentionService

    logRetentionService.saveRetentionDays(7)

    assert ConnectionLogger(tmp_path).retentionDays == 7
