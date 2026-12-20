"""Tests for the monitor view: buttons, status text and start/stop with a fake worker."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from PySide6.QtCore import Qt

from netScope.models.dropout import Dropout, DropoutEvent, dropoutEnded, dropoutStarted
from netScope.models.probeResult import ProbeResult
from netScope.services import logFolderService, logRetentionService, probeIntervalService
from netScope.services.connectionLogger import ConnectionLogger
from netScope.services.dropoutLogService import DropoutLog
from netScope.services.monitorWorker import MonitorWorker
from netScope.ui.monitor.monitorView import MonitorView

base = datetime(2026, 12, 17, 8, 0, 0, tzinfo=UTC)


def makeResults(second: float = 0, internet: bool = True, router: bool = True):
    time = base + timedelta(seconds=second)

    def one(name, address, ok, ping):
        return ProbeResult(
            time, name, address, ok, ping if ok else None, None if ok else "Timed out"
        )

    return [
        one("Router", "192.168.0.1", router, 2.0),
        one("Cloudflare", "1.1.1.1", internet, 22.0),
        one("Google", "8.8.8.8", internet, 21.0),
    ]


class FakeRound:
    def __init__(self, internet: bool = True) -> None:
        self.internet = internet

    def run(self) -> list[ProbeResult]:
        return makeResults(0, self.internet)


def fakeFactory(internet: bool = True):
    def factory(folder, interval) -> MonitorWorker:
        return MonitorWorker(FakeRound(internet), ConnectionLogger(folder, retentionDays=0), 0.05)

    return factory


def makeView(qtbot, tmp_path, internet: bool = True) -> tuple[MonitorView, list[str], list]:
    logFolderService.saveLogFolder(tmp_path / "logs")
    view = MonitorView(workerFactory=fakeFactory(internet))
    qtbot.addWidget(view)
    messages: list[str] = []
    errors: list = []
    view.statusMessage.connect(messages.append)
    view.errorMessage.connect(lambda title, text: errors.append((title, text)))
    return view, messages, errors


def testThreeButtonsAndAChartExist(qtbot, tmp_path) -> None:
    view, _, _ = makeView(qtbot, tmp_path)

    assert view.startStopButton.text() == "Start Logging"
    assert view.dropoutsButton.text() == "Dropouts"
    assert view.openFolderButton.text() == "Open Log Folder"
    assert view.chart is not None
    assert not view.isRunning


def testStartAndStopToggleTheButtonAndTheStatus(qtbot, tmp_path) -> None:
    view, messages, errors = makeView(qtbot, tmp_path)

    qtbot.mouseClick(view.startStopButton, Qt.MouseButton.LeftButton)
    assert view.isRunning
    assert view.startStopButton.text() == "Stop Logging"
    assert "2e9e44" in view.startStopButton.styleSheet()
    qtbot.waitUntil(lambda: any(m.startswith("Online") for m in messages), timeout=5000)
    assert "Router: 2 ms, Cloudflare: 22 ms, Google: 21 ms | Dropouts: 0" in messages[-1]

    qtbot.mouseClick(view.startStopButton, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: not view.isRunning, timeout=5000)

    assert view.startStopButton.text() == "Start Logging"
    assert view.startStopButton.styleSheet() == ""
    assert view.startStopButton.isEnabled()
    assert messages[-1] == "Stopped"
    assert errors == []
    assert view.chart.pointCount("Router") >= 1
    assert list((tmp_path / "logs").glob("netScope-2*.csv"))


def testItCanBeStartedAgainAfterStopping(qtbot, tmp_path) -> None:
    view, messages, _ = makeView(qtbot, tmp_path)
    for _ in range(2):
        view.startLogging()
        qtbot.waitUntil(lambda: view.chart.pointCount("Router") >= 1, timeout=5000)
        view.stopLogging()
        qtbot.waitUntil(lambda: not view.isRunning, timeout=5000)

    assert messages[-1] == "Stopped"


def testOfflineShowsSecondsAndTheDropoutCount(qtbot, tmp_path) -> None:
    view, messages, _ = makeView(qtbot, tmp_path, internet=False)
    view.startLogging()

    qtbot.waitUntil(lambda: any("Dropouts: 1" in m for m in messages), timeout=5000)

    assert any(m.startswith("Offline (") and " s) | Dropouts: 1" in m for m in messages)
    qtbot.waitUntil(lambda: view.chart.activeBandCount() == 1, timeout=5000)
    view.stopLogging()
    qtbot.waitUntil(lambda: not view.isRunning, timeout=5000)
    qtbot.waitUntil(lambda: view.chart.activeBandCount() == 0, timeout=5000)
    assert view.chart.bandCount() == 1


def testStatusTextForOnlineAndOffline(qtbot, tmp_path) -> None:
    view, _, _ = makeView(qtbot, tmp_path)

    assert view.liveStatusText(makeResults(0, router=False)).startswith(
        "Online \u2014 Router: no answer, Cloudflare: 22 ms"
    )
    assert view.liveStatusText(makeResults(1, internet=False)) == "Offline (0 s) | Dropouts: 0"
    assert view.liveStatusText(makeResults(5, internet=False)) == "Offline (4 s) | Dropouts: 0"


def testDropoutEventsReachTheChartAndTheCount(qtbot, tmp_path) -> None:
    view, _, _ = makeView(qtbot, tmp_path)
    dropout = Dropout(base)

    view.onDropoutStateChanged(DropoutEvent(dropoutStarted, dropout))
    assert view.chart.activeBandCount() == 1
    ended = Dropout(base, base + timedelta(seconds=4))
    view.onDropoutStateChanged(DropoutEvent(dropoutEnded, ended))

    assert view.chart.activeBandCount() == 0 and view.chart.bandCount() == 1


def testDropoutsButtonOpensTheWindow(qtbot, tmp_path) -> None:
    view, messages, errors = makeView(qtbot, tmp_path)
    DropoutLog(tmp_path / "logs").writeDropout(Dropout(base.replace(tzinfo=None)))

    qtbot.mouseClick(view.dropoutsButton, Qt.MouseButton.LeftButton)

    dialog = view.dropoutsDialog
    assert dialog is not None and dialog.isVisible()
    assert dialog.windowTitle() == "Dropouts"
    assert dialog.table.rowCount() == 1
    assert messages == [] and errors == []


def testASecondClickReusesAndRefreshesTheWindow(qtbot, tmp_path) -> None:
    view, _, _ = makeView(qtbot, tmp_path)
    view.onDropoutsClicked()
    dialog = view.dropoutsDialog
    assert dialog is not None and dialog.table.rowCount() == 0
    dialog.close()

    DropoutLog(tmp_path / "logs").writeDropout(Dropout(base.replace(tzinfo=None)))
    view.onDropoutsClicked()

    assert view.dropoutsDialog is dialog and dialog.isVisible()
    assert dialog.table.rowCount() == 1


def testTheOpenWindowRefreshesWhenADropoutStartsAndEnds(qtbot, tmp_path) -> None:
    view, _, _ = makeView(qtbot, tmp_path, internet=False)
    view.onDropoutsClicked()
    dialog = view.dropoutsDialog
    assert dialog is not None

    view.startLogging()
    qtbot.waitUntil(lambda: dialog.table.rowCount() == 1, timeout=5000)
    assert dialog.table.item(0, 5).text() == "In progress"

    view.stopLogging()
    qtbot.waitUntil(lambda: not view.isRunning, timeout=5000)
    qtbot.waitUntil(lambda: dialog.table.item(0, 1).text() != "", timeout=5000)
    assert dialog.table.item(0, 5).text() == "App stopped during dropout"


def testAReadProblemInTheWindowGoesToTheErrorDialogPath(qtbot, tmp_path) -> None:
    view, _, errors = makeView(qtbot, tmp_path)
    view.onDropoutsClicked()
    assert view.dropoutsDialog is not None

    view.dropoutsDialog.errorMessage.emit("Dropouts", "Could not read the dropouts file.")

    assert errors == [("Dropouts", "Could not read the dropouts file.")]


def testShutdownClosesTheDropoutsWindow(qtbot, tmp_path) -> None:
    view, _, _ = makeView(qtbot, tmp_path)
    view.onDropoutsClicked()
    assert view.dropoutsDialog is not None and view.dropoutsDialog.isVisible()

    view.shutdown()

    assert not view.dropoutsDialog.isVisible()


def testOpenLogFolderCreatesItAndOpensIt(qtbot, tmp_path, monkeypatch) -> None:
    view, _, errors = makeView(qtbot, tmp_path)
    opened: list[str] = []
    monkeypatch.setattr(
        "netScope.ui.monitor.monitorView.QDesktopServices.openUrl",
        lambda url: opened.append(url.toString()) or True,
    )

    view.openFolderButton.click()

    assert (tmp_path / "logs").is_dir()
    assert len(opened) == 1 and opened[0].startswith("file:") and opened[0].endswith("logs")
    assert errors == []


def testOpenLogFolderFailureIsAnError(qtbot, tmp_path, monkeypatch) -> None:
    view, messages, errors = makeView(qtbot, tmp_path)
    monkeypatch.setattr(
        "netScope.ui.monitor.monitorView.QDesktopServices.openUrl", lambda url: False
    )

    view.openFolderButton.click()

    assert len(errors) == 1 and errors[0][0] == "Log Folder"


def testAnUnusableLogFolderIsAnErrorAndNothingStarts(qtbot, tmp_path) -> None:
    view, _, errors = makeView(qtbot, tmp_path)
    blocker = tmp_path / "afile"
    blocker.write_text("x")
    logFolderService.saveLogFolder(blocker / "inside")

    view.startLogging()

    assert not view.isRunning
    assert len(errors) == 1 and errors[0][0] == "Log Folder"
    assert view.startStopButton.text() == "Start Logging"


def testAWorkerErrorGoesToTheErrorDialogPath(qtbot, tmp_path) -> None:
    view, _, errors = makeView(qtbot, tmp_path)

    view.onWorkerError("something broke")

    assert errors == [("Monitoring Problem", "something broke")]


def testShutdownStopsTheWorker(qtbot, tmp_path) -> None:
    view, _, _ = makeView(qtbot, tmp_path)
    view.startLogging()
    worker = view._worker
    qtbot.waitUntil(lambda: view.chart.pointCount("Router") >= 1, timeout=5000)

    view.shutdown()

    assert worker is not None and not worker.isRunning()
    assert not view.isRunning
    view.shutdown()  # safe to call twice


def testSavedSettingsReachARunningWorker(qtbot, tmp_path) -> None:
    view, _, _ = makeView(qtbot, tmp_path)
    view.startLogging()
    worker = view._worker
    assert worker is not None
    qtbot.waitUntil(lambda: view.chart.pointCount("Router") >= 1, timeout=5000)

    probeIntervalService.saveInterval(0.5)
    logFolderService.saveLogFolder(tmp_path / "moved")
    logRetentionService.saveRetentionDays(5)
    view.applySettings()

    assert worker.intervalSeconds == 0.5
    qtbot.waitUntil(lambda: any((tmp_path / "moved").glob("netScope-2*.csv")), timeout=5000)
    view.stopLogging()
    qtbot.waitUntil(lambda: not view.isRunning, timeout=5000)


def testAnOpenDropoutsWindowReadsTheNewFolder(qtbot, tmp_path) -> None:
    view, _, _ = makeView(qtbot, tmp_path)
    view.onDropoutsClicked()
    assert view.dropoutsDialog is not None and view.dropoutsDialog.table.rowCount() == 0
    DropoutLog(tmp_path / "other").writeDropout(Dropout(base.replace(tzinfo=None)))

    logFolderService.saveLogFolder(tmp_path / "other")
    view.applySettings()

    assert view.dropoutsDialog.table.rowCount() == 1


def testApplyingSettingsWhileStoppedIsSafe(qtbot, tmp_path) -> None:
    view, _, errors = makeView(qtbot, tmp_path)

    view.applySettings()

    assert errors == [] and not view.isRunning


def testTheZoomBarIsRightAlignedOnTheTopButtonRow(qtbot) -> None:
    view = MonitorView()
    qtbot.addWidget(view)
    row = view.layout().itemAt(0).layout()
    widgets = [row.itemAt(i).widget() for i in range(row.count())]

    assert widgets[:3] == [view.startStopButton, view.dropoutsButton, view.openFolderButton]
    assert row.itemAt(3).spacerItem() is not None
    assert widgets[4] is view.chart.zoomBar
    assert view.networkLabel not in widgets
