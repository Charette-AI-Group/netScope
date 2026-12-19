"""Tests for the background connections thread."""

from __future__ import annotations

import time

from netScope.models.connectionEntry import ConnectionEntry
from netScope.services.activity.connectionsWorker import ConnectionsWorker


class FakeService:
    def __init__(self, broken: bool = False) -> None:
        self.broken = broken
        self.calls = 0

    def snapshot(self):
        self.calls += 1
        if self.broken:
            raise RuntimeError("boom")
        return [ConnectionEntry("app.exe", "1.1.1.1", "", 443, "TCP", 1)]


def testItEmitsSnapshots(qtbot) -> None:
    worker = ConnectionsWorker(FakeService(), 0.02)
    got: list = []
    worker.connectionsUpdated.connect(got.append)
    worker.start()
    qtbot.waitUntil(lambda: len(got) >= 3, timeout=5000)
    worker.requestStop()
    assert worker.wait(5000)
    assert got[0][0].programName == "app.exe"


def testStopIsPrompt(qtbot) -> None:
    worker = ConnectionsWorker(FakeService(), 30)
    worker.start()
    qtbot.wait(100)
    started = time.monotonic()
    worker.requestStop()
    assert worker.wait(5000)
    assert time.monotonic() - started < 2.0


def testAnErrorIsReportedOnceAndTheThreadGoesOn(qtbot) -> None:
    service = FakeService(broken=True)
    worker = ConnectionsWorker(service, 0.02)
    errors: list[str] = []
    worker.workerError.connect(errors.append)
    worker.start()
    qtbot.waitUntil(lambda: service.calls >= 4, timeout=5000)
    worker.requestStop()
    assert worker.wait(5000)
    assert len(errors) == 1
