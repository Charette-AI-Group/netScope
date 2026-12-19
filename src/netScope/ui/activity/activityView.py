"""The Activity Monitoring tab: how much data goes in and out of a network adapter."""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import Qt, QThread
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from netScope import appConfig
from netScope.models.activeNetwork import ActiveNetworkInfo
from netScope.models.connectionEntry import ConnectionEntry, ConnectionSpeedSample
from netScope.models.dropout import DropoutEvent, dropoutEnded, dropoutStarted
from netScope.models.trafficSample import TrafficSample
from netScope.services.activity import adapterSettingsService
from netScope.services.activity.connectionsService import HostLookup
from netScope.services.activity.connectionsWorker import ConnectionsWorker
from netScope.services.activity.detailedSpeedsService import mergeSpeeds
from netScope.services.activity.detailedSpeedsWorker import DetailedSpeedsWorker
from netScope.services.activity.trafficService import TrafficSampler, autoAdapter, listAdapters
from netScope.services.activity.trafficWorker import TrafficWorker
from netScope.ui.activity.connectionsTableWidget import ConnectionsTableWidget
from netScope.ui.activity.trafficChartsWidget import TrafficChartsWidget
from netScope.ui.widgets.reportingView import ReportingView

logger = logging.getLogger(__name__)

WorkerFactory = Callable[[str], TrafficWorker]
ConnectionsWorkerFactory = Callable[[], ConnectionsWorker]
DetailedSpeedsWorkerFactory = Callable[[], DetailedSpeedsWorker]

startText = "Start Monitoring"
stopText = "Stop Monitoring"
detailedStartText = "Detailed Speeds (Admin)"
detailedStartingText = "Starting Detailed Speeds..."
detailedStopText = "Stop Detailed Speeds"
autoText = "Auto"
runningButtonStyle = (
    "QPushButton { background-color: #2e9e44; color: white; font-weight: bold; }"
    "QPushButton:disabled { background-color: #8fbf9a; }"
)


def createTrafficWorker(adapterName: str) -> TrafficWorker:
    return TrafficWorker(TrafficSampler(adapterName))


def formatKbps(value: float) -> str:
    """53.3 Kbps, or 10,775 Kbps for large numbers (no decimals above 1000)."""
    if value >= 1000:
        return f"{value:,.0f} Kbps"
    return f"{value:,.1f} Kbps"


def formatBytes(count: int) -> str:
    """Bytes as KB, MB or GB, whichever reads best."""
    size = float(count)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:,.0f} {unit}" if unit == "B" else f"{size:,.1f} {unit}"
        size /= 1024
    return f"{size:,.1f} GB"


class ActivityView(ReportingView):
    """Buttons and adapter choice on top, live numbers, traffic charts, and connections table."""

    def __init__(
        self,
        workerFactory: WorkerFactory = createTrafficWorker,
        parent: QWidget | None = None,
        connectionsWorkerFactory: ConnectionsWorkerFactory = ConnectionsWorker,
        detailedSpeedsWorkerFactory: DetailedSpeedsWorkerFactory = DetailedSpeedsWorker,
    ) -> None:
        super().__init__(parent)
        self._workerFactory = workerFactory
        self._connectionsWorkerFactory = connectionsWorkerFactory
        self._detailedSpeedsWorkerFactory = detailedSpeedsWorkerFactory
        self._worker: TrafficWorker | None = None
        self._connectionsWorker: ConnectionsWorker | None = None
        self._detailedWorker: DetailedSpeedsWorker | None = None
        self._detailedActive = False
        self._detailedCanceled = False
        self._detailedHadError = False
        self._latestConnections: list[ConnectionEntry] = []
        self._latestSpeeds: list[ConnectionSpeedSample] = []
        self._lastSample: TrafficSample | None = None
        self._networkText = "..."

        self.startStopButton = QPushButton(startText)
        self.startStopButton.setObjectName("activityStartStopButton")
        self.startStopButton.clicked.connect(self.onStartStopClicked)
        self.adapterLabel = QLabel("Adapter:")
        self.adapterCombo = QComboBox()
        self.adapterCombo.setObjectName("adapterCombo")
        self.adapterCombo.setMinimumWidth(160)
        self.adapterCombo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.adapterCombo.setMinimumContentsLength(12)
        self.fillAdapterList()
        self.adapterCombo.currentIndexChanged.connect(self.onAdapterChanged)
        self.detailedSpeedsButton = QPushButton(detailedStartText)
        self.detailedSpeedsButton.setObjectName("detailedSpeedsButton")
        self.detailedSpeedsButton.clicked.connect(self.onDetailedSpeedsClicked)

        self.statsLabel = QLabel()
        self.statsLabel.setObjectName("activityStatsLabel")
        # Let the window stay small: a long stats line must not set the minimum width.
        self.statsLabel.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.charts = TrafficChartsWidget()
        self.connectionsTable = ConnectionsTableWidget()
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setObjectName("activitySplitter")
        self.splitter.addWidget(self.charts)
        self.splitter.addWidget(self.connectionsTable)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setChildrenCollapsible(False)
        self.showStats(None)

        toolbar = QWidget()
        toolbar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        buttonRow = QHBoxLayout(toolbar)
        buttonRow.setContentsMargins(0, 0, 0, 0)
        buttonRow.addWidget(self.startStopButton)
        buttonRow.addSpacing(12)
        buttonRow.addWidget(self.adapterLabel)
        buttonRow.addWidget(self.adapterCombo)
        buttonRow.addSpacing(12)
        buttonRow.addWidget(self.detailedSpeedsButton)
        buttonRow.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(toolbar)
        layout.addWidget(self.statsLabel)
        layout.addWidget(self.splitter, stretch=1)

    def setActiveNetwork(self, info: ActiveNetworkInfo) -> None:
        """Show which network is being monitored, at the start of the stats line."""
        self._networkText = info.displayText()
        self.showStats(self._lastSample)

    @property
    def isRunning(self) -> bool:
        return self._worker is not None

    @property
    def isDetailedSpeedsRunning(self) -> bool:
        return self._detailedWorker is not None

    # ---- adapter choice ----

    def fillAdapterList(self) -> None:
        """Auto first, then every adapter. The saved choice is selected."""
        self.adapterCombo.blockSignals(True)
        self.adapterCombo.clear()
        self.adapterCombo.addItem(autoText, autoAdapter)
        try:
            names = [adapter.name for adapter in listAdapters()]
        except Exception as error:  # noqa: BLE001
            logger.warning("Could not list the network adapters: %s", error)
            names = []
        for name in names:
            self.adapterCombo.addItem(name, name)
        saved = adapterSettingsService.loadAdapter()
        index = self.adapterCombo.findData(saved)
        if index < 0 and saved != autoAdapter:
            self.adapterCombo.addItem(saved, saved)  # saved before, not present now
            index = self.adapterCombo.count() - 1
        self.adapterCombo.setCurrentIndex(max(index, 0))
        self.adapterCombo.blockSignals(False)

    def setChartWindowMinutes(self, minutes: int) -> None:
        """Show this many minutes on both traffic charts, right away."""
        self.charts.setWindowMinutes(minutes)

    @property
    def selectedAdapter(self) -> str:
        data = self.adapterCombo.currentData()
        return data if isinstance(data, str) else autoAdapter

    def onAdapterChanged(self, _index: int) -> None:
        adapter = self.selectedAdapter
        adapterSettingsService.saveAdapter(adapter)
        self.charts.clear()
        self.showStats(None)
        if self._worker is not None:
            self._worker.setAdapter(adapter)

    # ---- start and stop ----

    def onStartStopClicked(self) -> None:
        if self._worker is None:
            self.startMonitoring()
        else:
            self.stopMonitoring()

    def startMonitoring(self) -> None:
        if self._worker is not None:
            return
        worker = self._workerFactory(self.selectedAdapter)
        worker.sampleRecorded.connect(self.onSampleRecorded)
        worker.adapterUnavailable.connect(self.onAdapterUnavailable)
        worker.workerError.connect(self.onWorkerError)
        worker.finished.connect(self.onWorkerFinished)
        self._worker = worker
        self.charts.clear()
        self.showStats(None)
        self.startStopButton.setText(stopText)
        self.startStopButton.setStyleSheet(runningButtonStyle)
        self.reportStatus("Activity monitoring started.")
        worker.start()
        self._startConnections()

    def _startConnections(self) -> None:
        worker = self._connectionsWorkerFactory()
        worker.connectionsUpdated.connect(self.onConnectionsUpdated)
        worker.workerError.connect(self.onWorkerError)
        worker.finished.connect(self.onConnectionsWorkerFinished)
        self._connectionsWorker = worker
        worker.start()

    def stopMonitoring(self) -> None:
        """Stop all activity threads. The table keeps its last list so it can still be read."""
        if self._worker is None:
            return
        self.startStopButton.setEnabled(False)
        self._worker.requestStop()
        if self._connectionsWorker is not None:
            self._connectionsWorker.requestStop()
        if self._detailedWorker is not None:
            self.detailedSpeedsButton.setEnabled(False)
            self._detailedWorker.requestStop()

    # ---- Detailed Speeds (Admin / ETW) ----

    def onDetailedSpeedsClicked(self) -> None:
        if self._detailedWorker is None:
            self.startDetailedSpeeds()
        else:
            self.stopDetailedSpeeds()

    def startDetailedSpeeds(self) -> None:
        if self._detailedWorker is not None:
            return
        if self._worker is None:
            self.startMonitoring()
        self._detailedActive = False
        self._detailedCanceled = False
        self._detailedHadError = False
        self._latestSpeeds = []
        self.detailedSpeedsButton.setText(detailedStartingText)
        self.detailedSpeedsButton.setEnabled(False)
        self.reportStatus("Waiting for Administrator permission...")

        worker = self._detailedSpeedsWorkerFactory()
        worker.connected.connect(self.onDetailedConnected)
        worker.speedsUpdated.connect(self.onDetailedSpeedsUpdated)
        worker.canceled.connect(self.onDetailedCanceled)
        worker.workerError.connect(self.onDetailedWorkerError)
        worker.finished.connect(self.onDetailedWorkerFinished)
        self._detailedWorker = worker
        worker.start()

    def stopDetailedSpeeds(self) -> None:
        if self._detailedWorker is None:
            return
        self.detailedSpeedsButton.setEnabled(False)
        self._detailedWorker.requestStop()

    def shutdown(self) -> None:
        """Stop all workers and wait for them. Called when the window closes."""
        worker = self._worker
        connectionsWorker = self._connectionsWorker
        detailedWorker = self._detailedWorker
        self._worker = None
        self._connectionsWorker = None
        self._detailedWorker = None
        self._detailedActive = False
        for thread, label in (
            (detailedWorker, "detailed speeds"),
            (worker, "traffic"),
            (connectionsWorker, "connections"),
        ):
            if thread is not None:
                thread.blockSignals(True)
                thread.requestStop()
                if not thread.wait(appConfig.workerStopWaitMs):
                    logger.warning("The %s thread did not stop in time", label)

    # ---- worker signals ----

    def onSampleRecorded(self, sample: TrafficSample) -> None:
        if self._worker is None:
            return
        self.charts.addSample(sample)
        self.showStats(sample)

    def onConnectionsUpdated(self, entries: list[ConnectionEntry]) -> None:
        if self._connectionsWorker is None:
            return
        self._latestConnections = list(entries)
        self._refreshConnectionsTable()

    def onDetailedConnected(self) -> None:
        if self._detailedWorker is None:
            return
        self._detailedActive = True
        self.connectionsTable.setDetailedSpeedsEnabled(True)
        self.detailedSpeedsButton.setText(detailedStopText)
        self.detailedSpeedsButton.setStyleSheet(runningButtonStyle)
        self.detailedSpeedsButton.setEnabled(True)
        self.reportStatus("Detailed speeds active.")
        self._refreshConnectionsTable()

    def onDetailedSpeedsUpdated(self, samples: list[ConnectionSpeedSample]) -> None:
        if self._detailedWorker is None or not self._detailedActive:
            return
        self._latestSpeeds = list(samples)
        self._refreshConnectionsTable()

    def onDetailedCanceled(self) -> None:
        self._detailedCanceled = True

    def onDetailedWorkerError(self, message: str) -> None:
        self._detailedHadError = True
        self.reportError("Detailed Speeds", message)

    def onDetailedWorkerFinished(self) -> None:
        worker, self._detailedWorker = self._detailedWorker, None
        if worker is not None:
            worker.deleteLater()
        wasActive = self._detailedActive
        canceled = self._detailedCanceled
        hadError = self._detailedHadError
        self._detailedActive = False
        self._detailedCanceled = False
        self._detailedHadError = False
        self._latestSpeeds = []
        self.connectionsTable.setDetailedSpeedsEnabled(False)
        self.detailedSpeedsButton.setText(detailedStartText)
        self.detailedSpeedsButton.setStyleSheet("")
        self.detailedSpeedsButton.setEnabled(True)
        if self._latestConnections:
            self.connectionsTable.setEntries(self._latestConnections)
        if canceled:
            self.reportStatus("Detailed speeds canceled.")
        elif wasActive and not hadError and self._worker is not None:
            self.reportStatus("Detailed speeds stopped.")
        self._finishStopIfDone()

    def onDropoutEvent(self, event: DropoutEvent) -> None:
        """A dropout started or ended (told by the Dropouts Monitoring tab)."""
        if event.kind == dropoutStarted:
            self.charts.startDropout(event.dropout.start)
        elif event.kind == dropoutEnded and event.dropout.end is not None:
            self.charts.endDropout(event.dropout.start, event.dropout.end)

    def onAdapterUnavailable(self, message: str) -> None:
        self.statsLabel.setText(message + " Choose another adapter, or Auto.")

    def _finishConnectionsWorker(self) -> None:
        worker, self._connectionsWorker = self._connectionsWorker, None
        if worker is not None:
            worker.deleteLater()

    def onWorkerError(self, message: str) -> None:
        self.reportError("Activity Monitoring", message)

    def _workerStillRunning(self, worker: QThread | None) -> bool:
        return worker is not None and worker.isRunning()

    def onConnectionsWorkerFinished(self) -> None:
        self._finishStopIfDone()

    def onWorkerFinished(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
        self._finishStopIfDone()

    def _finishStopIfDone(self) -> None:
        """All running threads must have stopped before Start comes back."""
        if self._worker is not None:
            return
        if self._workerStillRunning(self._connectionsWorker):
            return
        if self._workerStillRunning(self._detailedWorker):
            return
        self._finishConnectionsWorker()
        self.startStopButton.setText(startText)
        self.startStopButton.setStyleSheet("")
        self.startStopButton.setEnabled(True)
        self.reportStatus("Activity monitoring stopped.")

    def _connectionsHostLookup(self) -> HostLookup | None:
        service = getattr(self._connectionsWorker, "_service", None)
        lookup = getattr(service, "hostLookup", None)
        return lookup if lookup is not None and hasattr(lookup, "lookup") else None

    def _refreshConnectionsTable(self) -> None:
        if self._detailedActive:
            merged = mergeSpeeds(
                self._latestConnections,
                self._latestSpeeds,
                hostLookup=self._connectionsHostLookup(),
            )
            self.connectionsTable.setEntries(merged)
        else:
            self.connectionsTable.setEntries(self._latestConnections)

    # ---- numbers ----

    def showStats(self, sample: TrafficSample | None) -> None:
        self._lastSample = sample
        network = f"Network: {self._networkText}    |    "
        if sample is None:
            self.statsLabel.setText(network + "Adapter: -    |    Receiving: -    |    Sending: -")
            return
        self.statsLabel.setText(
            network + f"Adapter: {sample.adapterName}    |    "
            f"Receiving: {formatKbps(sample.receiveKbps)}"
            f"   Peak: {formatKbps(sample.peakReceiveKbps)}"
            f"   Total: {formatBytes(sample.sessionReceivedBytes)}    |    "
            f"Sending: {formatKbps(sample.sendKbps)}"
            f"   Peak: {formatKbps(sample.peakSendKbps)}"
            f"   Total: {formatBytes(sample.sessionSentBytes)}"
        )
