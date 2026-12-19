"""Tests for the background monitor thread. A fake probe round replaces real pings."""

from __future__ import annotations

import threading
import time
from datetime import datetime

from logTestHelpers import makeRound, readCsv

from netScope.models.dropout import DropoutEvent, dropoutEnded, dropoutStarted
from netScope.models.probeResult import ProbeResult
from netScope.services.connectionLogger import ConnectionLogger
from netScope.services.dropoutLogService import eventEnded, eventStarted, stoppedNote
from netScope.services.monitorWorker import MonitorWorker


class FakeRound:
    """Gives a round each time; internetDown makes Cloudflare and Google fail."""

    def __init__(self, internetDown: bool = False, failures: int = 0) -> None:
        self.internetDown = internetDown
        self.failuresLeft = failures
        self.calls = 0

    def run(self) -> list[ProbeResult]:
        self.calls += 1
        if self.failuresLeft > 0:
            self.failuresLeft -= 1
            raise RuntimeError("boom")
        up = not self.internetDown
        return makeRound(datetime.now().astimezone(), cloudflare=up, google=up)


class Collector:
    def __init__(self, worker: MonitorWorker) -> None:
        self.rounds: list[list[ProbeResult]] = []
        self.events: list[DropoutEvent] = []
        self.errors: list[str] = []
        worker.roundCompleted.connect(self.rounds.append)
        worker.dropoutStateChanged.connect(self.events.append)
        worker.workerError.connect(self.errors.append)


def makeWorker(tmp_path, fakeRound: FakeRound, interval: float = 0.05) -> MonitorWorker:
    connectionLogger = ConnectionLogger(tmp_path / "logs", retentionDays=0)
    return MonitorWorker(fakeRound, connectionLogger, interval)


def testItEmitsRoundsAndWritesTheLog(qtbot, tmp_path) -> None:
    worker = makeWorker(tmp_path, FakeRound())
    seen = Collector(worker)

    worker.start()
    qtbot.waitUntil(lambda: len(seen.rounds) >= 3, timeout=5000)
    worker.requestStop()
    assert worker.wait(5000)

    assert [r.targetName for r in seen.rounds[0]] == ["Router", "Cloudflare", "Google"]
    assert seen.errors == []
    files = list((tmp_path / "logs").glob("netScope-2*.csv"))
    assert len(files) == 1
    assert len(readCsv(files[0])) >= 1 + 3 * 3


def testStopWakesTheWaitAtOnce(qtbot, tmp_path) -> None:
    worker = makeWorker(tmp_path, FakeRound(), interval=60)
    seen = Collector(worker)
    worker.start()
    qtbot.waitUntil(lambda: len(seen.rounds) >= 1, timeout=5000)

    startedAt = time.monotonic()
    worker.requestStop()

    assert worker.wait(5000)
    assert time.monotonic() - startedAt < 2.0


def testAnOpenDropoutIsClosedWhenStopping(qtbot, tmp_path) -> None:
    worker = makeWorker(tmp_path, FakeRound(internetDown=True))
    seen = Collector(worker)
    worker.start()
    qtbot.waitUntil(lambda: any(e.kind == dropoutStarted for e in seen.events), timeout=5000)

    worker.requestStop()
    assert worker.wait(5000)
    qtbot.waitUntil(lambda: seen.events[-1].kind == dropoutEnded, timeout=5000)

    assert seen.events[-1].dropout.endedByStop is True
    rows = readCsv(tmp_path / "logs" / "netScope-dropouts.csv")
    assert [row[0] for row in rows[1:]] == [eventStarted, eventEnded]
    assert rows[2][5] == stoppedNote


def testAnUnexpectedErrorIsReportedOnceAndTheThreadKeepsGoing(qtbot, tmp_path) -> None:
    worker = makeWorker(tmp_path, FakeRound(failures=3))
    seen = Collector(worker)

    worker.start()
    qtbot.waitUntil(lambda: len(seen.rounds) >= 2, timeout=5000)
    worker.requestStop()
    assert worker.wait(5000)

    assert len(seen.errors) == 1
    assert "boom" in seen.errors[0]


def testTheIntervalCanBeChangedAndHasAFloor(tmp_path) -> None:
    worker = makeWorker(tmp_path, FakeRound(), interval=2.0)
    assert worker.intervalSeconds == 2.0

    worker.intervalSeconds = 0.0

    assert worker.intervalSeconds > 0


def testAWorkerThatWasNeverStartedCanBeStoppedSafely(tmp_path) -> None:
    worker = makeWorker(tmp_path, FakeRound())

    worker.requestStop()

    assert not worker.isRunning()
    assert threading.active_count() >= 1


def testNewLogSettingsAreUsedBeforeTheNextRound(qtbot, tmp_path) -> None:
    connectionLogger = ConnectionLogger(tmp_path / "logs", retentionDays=0)
    worker = MonitorWorker(FakeRound(), connectionLogger, 0.05)
    seen = Collector(worker)
    newFolder = tmp_path / "newLogs"
    newFolder.mkdir()
    oldFile = newFolder / "netScope-2001-01-01.csv"
    oldFile.write_text("x")
    worker.start()
    qtbot.waitUntil(lambda: len(seen.rounds) >= 1, timeout=5000)

    worker.applyLogSettings(newFolder, 30)
    todaysFile = newFolder / f"netScope-{datetime.now().date().isoformat()}.csv"
    qtbot.waitUntil(todaysFile.exists, timeout=5000)
    worker.requestStop()
    assert worker.wait(5000)

    assert connectionLogger.retentionDays == 30
    assert connectionLogger.measurementLog.folder == newFolder
    assert connectionLogger.dropoutLog.folder == newFolder
    assert not oldFile.exists()  # cleaned up with the new days-to-keep


def testAShorterIntervalCutsTheWaitShort(qtbot, tmp_path) -> None:
    worker = makeWorker(tmp_path, FakeRound(), interval=60)
    seen = Collector(worker)
    worker.start()
    qtbot.waitUntil(lambda: len(seen.rounds) >= 1, timeout=5000)

    worker.intervalSeconds = 0.05

    qtbot.waitUntil(lambda: len(seen.rounds) >= 3, timeout=3000)
    worker.requestStop()
    assert worker.wait(5000)


def testSettingsSentJustBeforeStoppingStillApply(qtbot, tmp_path) -> None:
    connectionLogger = ConnectionLogger(tmp_path / "logs", retentionDays=0)
    worker = MonitorWorker(FakeRound(), connectionLogger, 60)
    seen = Collector(worker)
    worker.start()
    qtbot.waitUntil(lambda: len(seen.rounds) >= 1, timeout=5000)

    worker.applyLogSettings(tmp_path / "late", 12)
    worker.requestStop()
    assert worker.wait(5000)

    assert connectionLogger.retentionDays == 12
    assert connectionLogger.measurementLog.folder == tmp_path / "late"
