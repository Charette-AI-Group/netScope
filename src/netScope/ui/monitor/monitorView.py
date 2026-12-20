"""The main screen: Start/Stop, Dropouts and Open Log Folder buttons, and the live chart."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from netScope import appConfig
from netScope.models.activeNetwork import ActiveNetworkInfo
from netScope.models.dropout import DropoutEvent, dropoutEnded, dropoutStarted
from netScope.models.probeResult import ProbeResult
from netScope.services import logFolderService, logRetentionService, probeIntervalService
from netScope.services.monitorWorker import MonitorWorker, connectedNetworkName, createMonitorWorker
from netScope.ui.dropouts.dropoutsDialog import DropoutsDialog
from netScope.ui.monitor.liveChartWidget import LiveChartWidget
from netScope.ui.widgets.reportingView import ReportingView

logger = logging.getLogger(__name__)

WorkerFactory = Callable[[Path, float], MonitorWorker]

startText = "Start Logging"
stopText = "Stop Logging"
stoppedStatus = "Stopped"
runningButtonStyle = (
    "QPushButton { background-color: #2e9e44; color: white; font-weight: bold; }"
    "QPushButton:disabled { background-color: #8fbf9a; }"
)


class MonitorView(ReportingView):
    """Buttons on top, the live chart below. Starts and stops the background worker."""

    # A DropoutEvent: a dropout started or ended. Other views can listen to it.
    dropoutEventOccurred = Signal(object)

    def __init__(
        self,
        workerFactory: WorkerFactory = createMonitorWorker,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._workerFactory = workerFactory
        self._worker: MonitorWorker | None = None
        self._dropoutCount = 0
        self._offlineSince: datetime | None = None
        self._activeDropoutStart: datetime | None = None
        self.dropoutsDialog: DropoutsDialog | None = None
        # Last network seen while connected; a dropout is saved with this name.
        self._lastConnectedNetwork = ""

        self.startStopButton = QPushButton(startText)
        self.startStopButton.setObjectName("startStopButton")
        self.startStopButton.clicked.connect(self.onStartStopClicked)
        self.dropoutsButton = QPushButton("Dropouts")
        self.dropoutsButton.setObjectName("dropoutsButton")
        self.dropoutsButton.clicked.connect(self.onDropoutsClicked)
        self.openFolderButton = QPushButton("Open Log Folder")
        self.openFolderButton.setObjectName("openFolderButton")
        self.openFolderButton.clicked.connect(self.onOpenFolderClicked)
        self.chart = LiveChartWidget()

        buttonRow = QHBoxLayout()
        buttonRow.addWidget(self.startStopButton)
        buttonRow.addWidget(self.dropoutsButton)
        buttonRow.addWidget(self.openFolderButton)
        buttonRow.addStretch()
        buttonRow.addWidget(self.chart.zoomBar)  # zoom controls, right-aligned
        # The network is shown on its own line under the buttons, as on the Activity tab.
        self.networkLabel = QLabel("Network: ...")
        self.networkLabel.setObjectName("monitorNetworkLabel")
        self.networkLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = self.networkLabel.font()
        font.setBold(True)
        self.networkLabel.setFont(font)
        layout = QVBoxLayout(self)
        layout.addLayout(buttonRow)
        layout.addWidget(self.networkLabel)
        layout.addWidget(self.chart, stretch=1)

    def setActiveNetwork(self, info: ActiveNetworkInfo) -> None:
        """Show which network is being monitored, on the line under the buttons."""
        self.networkLabel.setText(f"Network: {info.displayText()}")
        name = connectedNetworkName(info)
        if name:
            self._lastConnectedNetwork = name
            if self._worker is not None:
                self._worker.setNetworkName(name)

    @property
    def isRunning(self) -> bool:
        return self._worker is not None

    def reportIdle(self) -> None:
        self.reportStatus(stoppedStatus)

    # ---- buttons ----

    def onStartStopClicked(self) -> None:
        if self._worker is None:
            self.startLogging()
        else:
            self.stopLogging()

    def onDropoutsClicked(self) -> None:
        """Open the Dropouts window, or bring it to the front with fresh data."""
        if self.dropoutsDialog is None:
            self.dropoutsDialog = DropoutsDialog(
                activeStartProvider=lambda: self._activeDropoutStart, parent=self
            )
            self.dropoutsDialog.errorMessage.connect(self.reportError)
        else:
            self.dropoutsDialog.refresh()
        self.dropoutsDialog.show()
        self.dropoutsDialog.raise_()
        self.dropoutsDialog.activateWindow()

    def onOpenFolderClicked(self) -> None:
        folder = logFolderService.loadLogFolder()
        try:
            logFolderService.ensureLogFolder(folder)
        except OSError as error:
            self.reportError(
                "Log Folder", f"The log folder could not be created.\n\n{folder}\n\n{error}"
            )
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self.reportError(
                "Log Folder", f"File Explorer could not open the log folder.\n\n{folder}"
            )

    # ---- start and stop ----

    def startLogging(self) -> None:
        if self._worker is not None:
            return
        folder = logFolderService.loadLogFolder()
        try:
            logFolderService.ensureLogFolder(folder)
        except OSError as error:
            self.reportError(
                "Log Folder", f"The log folder could not be created.\n\n{folder}\n\n{error}"
            )
            return
        worker = self._workerFactory(folder, probeIntervalService.loadInterval())
        worker.roundCompleted.connect(self.onRoundCompleted)
        worker.dropoutStateChanged.connect(self.onDropoutStateChanged)
        worker.workerError.connect(self.onWorkerError)
        worker.finished.connect(self.onWorkerFinished)
        self._worker = worker
        if self._lastConnectedNetwork:
            worker.setNetworkName(self._lastConnectedNetwork)
        self._dropoutCount = 0
        self._offlineSince = None
        self._activeDropoutStart = None
        self.chart.addBreak()
        self._showRunningButton()
        self.reportStatus("Logging started...")
        worker.start()

    def setChartWindowMinutes(self, minutes: int) -> None:
        """Show this many minutes on the live chart, right away."""
        self.chart.setWindowMinutes(minutes)

    def applySettings(self) -> None:
        """Use the saved settings right away (called after Settings > Save).

        A running worker gets the new interval now, and the new folder and days to
        keep before its next round. An open Dropouts window reads the new folder.
        """
        if self._worker is not None:
            self._worker.intervalSeconds = probeIntervalService.loadInterval()
            self._worker.applyLogSettings(
                logFolderService.loadLogFolder(), logRetentionService.loadRetentionDays()
            )
        if self.dropoutsDialog is not None and self.dropoutsDialog.isVisible():
            self.dropoutsDialog.refresh()

    def stopLogging(self) -> None:
        """Ask the worker to stop; the button comes back when it has really finished."""
        if self._worker is None:
            return
        self.startStopButton.setEnabled(False)
        self.reportStatus("Stopping...")
        self._worker.requestStop()

    def shutdown(self) -> None:
        """Close the Dropouts window, stop the worker and wait for it (window closing)."""
        if self.dropoutsDialog is not None:
            self.dropoutsDialog.close()
        worker = self._worker
        if worker is None:
            return
        self._worker = None
        worker.blockSignals(True)  # the window is going away; nobody needs more updates
        worker.requestStop()
        if not worker.wait(appConfig.workerStopWaitMs):
            logger.warning("The monitor thread did not stop in time")

    # ---- worker signals ----

    def onRoundCompleted(self, results: list[ProbeResult]) -> None:
        self.chart.addRound(results)
        if self._worker is not None:
            self._showLiveStatus(results)

    def onDropoutStateChanged(self, event: DropoutEvent) -> None:
        if event.kind == dropoutStarted:
            self._dropoutCount += 1
            self._activeDropoutStart = event.dropout.start
            self.chart.startDropout(event.dropout.start)
        elif event.kind == dropoutEnded and event.dropout.end is not None:
            self._activeDropoutStart = None
            self.chart.endDropout(event.dropout.start, event.dropout.end)
        self.dropoutEventOccurred.emit(event)
        # The row is already in the file (the worker writes it before telling us).
        if self.dropoutsDialog is not None and self.dropoutsDialog.isVisible():
            self.dropoutsDialog.refresh()

    def onWorkerError(self, message: str) -> None:
        self.reportError("Monitoring Problem", message)

    def onWorkerFinished(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
        self._activeDropoutStart = None
        self._showStoppedButton()
        self.reportIdle()

    # ---- helpers ----

    def _showRunningButton(self) -> None:
        self.startStopButton.setText(stopText)
        self.startStopButton.setStyleSheet(runningButtonStyle)
        self.startStopButton.setEnabled(True)

    def _showStoppedButton(self) -> None:
        self.startStopButton.setText(startText)
        self.startStopButton.setStyleSheet("")
        self.startStopButton.setEnabled(True)

    def _showLiveStatus(self, results: Sequence[ProbeResult]) -> None:
        self.reportStatus(self.liveStatusText(results))

    def liveStatusText(self, results: Sequence[ProbeResult]) -> str:
        """For example: Online - Router: 2 ms, Cloudflare: 22 ms | Dropouts: 0"""
        internet = [r for r in results if r.targetName in appConfig.internetTargetNames]
        online = not internet or any(r.success for r in internet)
        suffix = f"Dropouts: {self._dropoutCount}"
        if online:
            self._offlineSince = None
            pings = ", ".join(_pingText(result) for result in results)
            return f"Online \u2014 {pings} | {suffix}"
        roundTime = min(r.timestamp for r in results)
        if self._offlineSince is None:
            self._offlineSince = roundTime
        seconds = max(0, round((roundTime - self._offlineSince).total_seconds()))
        return f"Offline ({seconds} s) | {suffix}"


def _pingText(result: ProbeResult) -> str:
    if result.success and result.roundTripMs is not None:
        return f"{result.targetName}: {result.roundTripMs:.0f} ms"
    return f"{result.targetName}: no answer"
