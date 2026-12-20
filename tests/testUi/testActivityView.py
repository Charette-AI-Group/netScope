"""Tests for the Activity Monitoring tab, with a fake traffic thread."""

from __future__ import annotations

import threading
from datetime import datetime

from PySide6.QtCore import Qt, QThread, Signal

from netScope.models.connectionEntry import ConnectionEntry
from netScope.models.trafficSample import TrafficSample
from netScope.services.activity.trafficWorker import TrafficWorker
from netScope.ui.activity.activityView import ActivityView, formatBytes, formatKbps
from netScope.ui.mainWindow import MainWindow


class FakeSampler:
    def __init__(self) -> None:
        self.adapters: list[str] = []

    def sample(self):
        return TrafficSample(datetime.now(), "Wi-Fi", 53.3, 25.7, 0, 0, 53.3, 25.7)

    def setAdapter(self, adapterName: str) -> None:
        self.adapters.append(adapterName)

    def reset(self) -> None:
        pass


def fakeFactory(adapterName: str) -> TrafficWorker:
    return TrafficWorker(FakeSampler(), 0.02)


def makeView(qtbot) -> ActivityView:
    view = ActivityView(workerFactory=fakeFactory)
    qtbot.addWidget(view)
    return view


def testTheAdapterListStartsWithAuto(qtbot) -> None:
    view = makeView(qtbot)
    assert view.adapterCombo.itemText(0) == "Auto"
    assert view.adapterCombo.count() >= 1
    assert view.selectedAdapter == "auto"
    assert view.startStopButton.text() == "Start Monitoring"


def testStartAndStop(qtbot) -> None:
    view = makeView(qtbot)
    qtbot.mouseClick(view.startStopButton, Qt.MouseButton.LeftButton)
    assert view.isRunning
    assert view.startStopButton.text() == "Stop Monitoring"
    qtbot.waitUntil(lambda: view.charts.pointCount() >= 2, timeout=5000)
    assert view.charts.receiveValues()[-1] == 53.3
    assert "Receiving: 53.3 Kbps" in view.statsLabel.text()
    assert "Adapter: Wi-Fi" in view.statsLabel.text()

    qtbot.mouseClick(view.startStopButton, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: not view.isRunning, timeout=5000)
    assert view.startStopButton.text() == "Start Monitoring"
    assert view.startStopButton.isEnabled()


def testChangingTheAdapterIsSavedAndClearsTheCharts(qtbot) -> None:
    view = makeView(qtbot)
    if view.adapterCombo.count() < 2:
        view.adapterCombo.addItem("Wi-Fi", "Wi-Fi")
    view.startMonitoring()
    qtbot.waitUntil(lambda: view.charts.pointCount() >= 2, timeout=5000)

    view.adapterCombo.setCurrentIndex(1)
    assert view.charts.pointCount() == 0
    assert view.selectedAdapter == view.adapterCombo.itemData(1)
    view.shutdown()


def testShutdownStopsTheWorker(qtbot) -> None:
    view = makeView(qtbot)
    view.startMonitoring()
    worker = view._worker
    view.shutdown()
    assert worker is not None and not worker.isRunning()
    assert not view.isRunning
    view.shutdown()


def testNumberFormats() -> None:
    assert formatKbps(53.3) == "53.3 Kbps"
    assert formatKbps(10775.0) == "10,775 Kbps"
    assert formatBytes(500) == "500 B"
    assert formatBytes(2048) == "2.0 KB"
    assert formatBytes(5 * 1024 * 1024) == "5.0 MB"


def testTheMainWindowStopsActivityMonitoringWhenClosed(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    view = mainWindow.activityView
    assert isinstance(view, ActivityView)
    calls: list[str] = []
    view.shutdown = lambda: calls.append("activity")  # type: ignore[method-assign]
    mainWindow.close()
    assert calls == ["activity"]


class FakeConnectionsWorker(QThread):
    """Sends one fixed list of connections, then waits until asked to stop."""

    connectionsUpdated = Signal(object)
    workerError = Signal(str)
    created: list = []

    def __init__(self) -> None:
        super().__init__()

        self._stopEvent = threading.Event()
        FakeConnectionsWorker.created.append(self)

    def requestStop(self) -> None:
        self._stopEvent.set()

    def run(self) -> None:
        entries = [ConnectionEntry("chrome.exe", "1.1.1.1", "one.one.one.one", 443, "TCP", 2)]
        self.connectionsUpdated.emit(entries)
        self._stopEvent.wait(30)


def makeViewWithConnections(qtbot) -> ActivityView:
    view = ActivityView(workerFactory=fakeFactory, connectionsWorkerFactory=FakeConnectionsWorker)
    qtbot.addWidget(view)
    return view


def testTheChartsAreAboveTheTableInASplitter(qtbot) -> None:
    view = makeView(qtbot)
    assert view.splitter.count() == 2
    assert view.splitter.widget(0) is view.charts
    assert view.splitter.widget(1) is view.connectionsTable
    assert view.splitter.orientation() == Qt.Orientation.Vertical


def testStartAndStopAlsoRunsTheConnectionsThread(qtbot) -> None:
    FakeConnectionsWorker.created.clear()
    view = makeViewWithConnections(qtbot)
    view.startMonitoring()
    connections = FakeConnectionsWorker.created[-1]
    qtbot.waitUntil(lambda: view.connectionsTable.rowCount() == 1, timeout=5000)
    assert connections.isRunning()
    assert view.connectionsTable.table.item(0, 0).text() == "chrome.exe"

    view.stopMonitoring()
    qtbot.waitUntil(lambda: view.startStopButton.isEnabled(), timeout=5000)
    assert view._connectionsWorker is None  # it stopped and was released
    assert not view.isRunning
    assert view.startStopButton.text() == "Start Monitoring"
    # The last list stays on screen, so it can still be read after Stop.
    assert view.connectionsTable.rowCount() == 1
    view.shutdown()


def testShutdownStopsTheConnectionsThread(qtbot) -> None:
    FakeConnectionsWorker.created.clear()
    view = makeViewWithConnections(qtbot)
    view.startMonitoring()
    connections = FakeConnectionsWorker.created[-1]
    qtbot.waitUntil(lambda: connections.isRunning(), timeout=5000)
    view.shutdown()
    assert not connections.isRunning()
    view.shutdown()


class FakeDetailedSpeedsWorker(QThread):
    """Fake elevated worker for testing UI states without UAC or ETW."""

    connected = Signal()
    speedsUpdated = Signal(object)
    canceled = Signal()
    workerError = Signal(str)
    mode = "normal"
    created: list = []

    def __init__(self) -> None:
        super().__init__()
        self._stopEvent = threading.Event()
        FakeDetailedSpeedsWorker.created.append(self)

    def requestStop(self) -> None:
        self._stopEvent.set()

    def run(self) -> None:
        if FakeDetailedSpeedsWorker.mode == "cancel":
            self.canceled.emit()
            return
        if FakeDetailedSpeedsWorker.mode == "error":
            self.workerError.emit("Could not start tracing")
            return
        self.connected.emit()
        from netScope.models.connectionEntry import ConnectionSpeedSample

        self.speedsUpdated.emit(
            [ConnectionSpeedSample("chrome.exe", "1.1.1.1", 443, "TCP", 320.5, 14.0)]
        )
        self._stopEvent.wait(30)


def makeViewWithDetailed(qtbot) -> ActivityView:
    view = ActivityView(
        workerFactory=fakeFactory,
        connectionsWorkerFactory=FakeConnectionsWorker,
        detailedSpeedsWorkerFactory=FakeDetailedSpeedsWorker,
    )
    qtbot.addWidget(view)
    return view


def testDetailedSpeedsStartsMonitoringShowsSpeedsAndStopsCleanly(qtbot) -> None:
    FakeDetailedSpeedsWorker.mode = "normal"
    FakeDetailedSpeedsWorker.created.clear()
    view = makeViewWithDetailed(qtbot)
    assert view.detailedSpeedsButton.text() == "Detailed Speeds (Admin)"
    assert not view.isRunning

    qtbot.mouseClick(view.detailedSpeedsButton, Qt.MouseButton.LeftButton)
    assert view.isRunning  # auto-started monitoring too
    qtbot.waitUntil(
        lambda: (
            view.detailedSpeedsButton.text() == "Stop Detailed Speeds"
            and view.connectionsTable.rowCount() >= 1
            and view.connectionsTable.table.item(0, 5).text() == "320.5 Kbps"
        ),
        timeout=5000,
    )
    assert view.connectionsTable.detailedSpeedsEnabled

    # Stopping Detailed Speeds returns to normal mode while monitoring keeps running.
    qtbot.mouseClick(view.detailedSpeedsButton, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(
        lambda: (
            not view.isDetailedSpeedsRunning
            and view.detailedSpeedsButton.text() == "Detailed Speeds (Admin)"
        ),
        timeout=5000,
    )
    assert not view.connectionsTable.detailedSpeedsEnabled
    assert view.isRunning
    view.shutdown()


def testDetailedSpeedsUacCancelDoesNotShowErrorDialog(qtbot) -> None:
    FakeDetailedSpeedsWorker.mode = "cancel"
    view = makeViewWithDetailed(qtbot)
    errors: list[tuple[str, str]] = []
    statuses: list[str] = []
    view.errorMessage.connect(lambda title, msg: errors.append((title, msg)))
    view.statusMessage.connect(statuses.append)

    view.startDetailedSpeeds()
    qtbot.waitUntil(
        lambda: not view.isDetailedSpeedsRunning and view.detailedSpeedsButton.isEnabled(),
        timeout=5000,
    )
    assert errors == []
    assert any("canceled" in s.lower() for s in statuses)
    assert view.detailedSpeedsButton.text() == "Detailed Speeds (Admin)"
    view.shutdown()


def testDetailedSpeedsUnexpectedErrorCallsReportError(qtbot) -> None:
    FakeDetailedSpeedsWorker.mode = "error"
    view = makeViewWithDetailed(qtbot)
    errors: list[tuple[str, str]] = []
    view.errorMessage.connect(lambda title, msg: errors.append((title, msg)))

    view.startDetailedSpeeds()
    qtbot.waitUntil(lambda: not view.isDetailedSpeedsRunning, timeout=5000)
    assert errors == [("Detailed Speeds", "Could not start tracing")]
    view.shutdown()


def testTheZoomBarIsRightAlignedOnTheTopButtonRow(qtbot) -> None:
    view = ActivityView()
    qtbot.addWidget(view)
    toolbar = view.layout().itemAt(0).widget()
    row = toolbar.layout()
    widgets = [row.itemAt(i).widget() for i in range(row.count())]

    assert widgets[0] is view.startStopButton
    assert widgets[-1] is view.charts.zoomBar
    assert row.itemAt(row.count() - 2).spacerItem() is not None
    assert view.charts.layout().count() == 1  # the charts no longer hold the zoom bar
