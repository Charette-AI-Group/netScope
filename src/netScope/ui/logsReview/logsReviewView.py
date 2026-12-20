"""The Logs Review tab: pick one or more daily CSV log files and graph them."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from netScope import appConfig
from netScope.models.logReviewData import LogFileItem, LogReviewData
from netScope.services import dropoutHistoryService, logFolderService
from netScope.services.logsReview.logReviewService import listDailyLogFiles, makeExternalFileItem
from netScope.services.logsReview.logReviewWorker import LogReviewWorker
from netScope.ui.logsReview.logsChartWidget import LogsChartWidget
from netScope.ui.widgets.reportingView import ReportingView

logger = logging.getLogger(__name__)

emptySummary = "Select one or more log files to graph."
loadingSummary = "Loading..."


def formatFileSize(sizeBytes: int) -> str:
    """File size as B, KB or MB, whichever reads best."""
    size = float(max(0, sizeBytes))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:,.0f} {unit}" if unit == "B" else f"{size:,.1f} {unit}"
        size /= 1024
    return f"{size:,.1f} GB"


def formatSummary(data: LogReviewData) -> str:
    """One-line summary of the loaded files, test count, dropouts and average pings."""
    fileCount = len(data.filePaths)
    if fileCount == 0:
        return emptySummary
    fileWord = "file" if fileCount == 1 else "files"
    dropoutCount = len(data.dropoutBands)
    dropoutWord = "dropout" if dropoutCount == 1 else "dropouts"
    parts = [
        f"{fileCount} {fileWord}",
        f"{data.totalRows:,} tests",
        f"{dropoutCount} {dropoutWord}",
    ]
    for name, series in data.series.items():
        if series.avgMs is not None:
            parts.append(f"{name} {series.avgMs:.1f} ms")
    return " · ".join(parts)


class LogsReviewView(ReportingView):
    """Left list of checkable CSV log files, right ping chart with shared zoom controls."""

    def __init__(
        self,
        logFolderProvider: Callable[[], Path] = logFolderService.loadLogFolder,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._logFolderProvider = logFolderProvider
        self._initialized = False
        self._requestId = 0
        self._worker: LogReviewWorker | None = None
        self._staleWorkers: list[LogReviewWorker] = []
        self._externalItems: list[LogFileItem] = []

        self.openFilesButton = QPushButton("Open Files...")
        self.openFilesButton.setObjectName("openLogFilesButton")
        self.openFilesButton.clicked.connect(self.onOpenFilesClicked)

        self.refreshButton = QPushButton("Refresh")
        self.refreshButton.setObjectName("refreshLogsButton")
        self.refreshButton.clicked.connect(self.onRefreshClicked)

        self.selectAllButton = QPushButton("Select All")
        self.selectAllButton.setObjectName("selectAllLogsButton")
        self.selectAllButton.clicked.connect(self.onSelectAllClicked)

        self.clearButton = QPushButton("Clear")
        self.clearButton.setObjectName("clearLogsButton")
        self.clearButton.clicked.connect(self.onClearClicked)

        self.chart = LogsChartWidget()

        buttonRow = QHBoxLayout()
        buttonRow.addWidget(self.openFilesButton)
        buttonRow.addWidget(self.refreshButton)
        buttonRow.addWidget(self.selectAllButton)
        buttonRow.addWidget(self.clearButton)
        buttonRow.addStretch()
        buttonRow.addWidget(self.chart.zoomBar)

        self.summaryLabel = QLabel(emptySummary)
        self.summaryLabel.setObjectName("logsSummaryLabel")
        self.summaryLabel.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self.fileList = QListWidget()
        self.fileList.setObjectName("logFileList")
        self.fileList.itemChanged.connect(self._onItemChanged)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("logsReviewSplitter")
        self.splitter.addWidget(self.fileList)
        self.splitter.addWidget(self.chart)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setSizes([200, 800])

        layout = QVBoxLayout(self)
        layout.addLayout(buttonRow)
        layout.addWidget(self.summaryLabel)
        layout.addWidget(self.splitter, stretch=1)

    # ---- lifecycle & folder refresh ----

    def ensureLoaded(self) -> None:
        """Populate the file list the first time the tab is opened and graph the newest file."""
        if self._initialized:
            return
        self._initialized = True
        self.refreshFileList(autoSelectLatest=True)

    def onLogFolderChanged(self) -> None:
        """Called when the user saves Settings; refresh the list if the tab has been loaded."""
        if self._initialized:
            self.refreshFileList(autoSelectLatest=True)

    def refreshFileList(self, autoSelectLatest: bool = False) -> None:
        """Reload the daily files from the log folder, keeping checked selections when possible."""
        checkedKeys = {self._pathKey(path) for path in self.checkedPaths()}
        folder = self._logFolderProvider()
        dailyItems = listDailyLogFiles(folder)
        dailyKeys = {self._pathKey(item.path) for item in dailyItems}
        externalItems = [
            item
            for item in self._externalItems
            if self._pathKey(item.path) not in dailyKeys and item.path.is_file()
        ]
        self._externalItems = externalItems
        allItems = dailyItems + externalItems

        self.fileList.blockSignals(True)
        try:
            self.fileList.clear()
            for fileItem in allItems:
                self._addListItem(fileItem, checked=self._pathKey(fileItem.path) in checkedKeys)
            if autoSelectLatest and not self.checkedPaths() and self.fileList.count() > 0:
                self.fileList.item(0).setCheckState(Qt.CheckState.Checked)
        finally:
            self.fileList.blockSignals(False)

        self._loadSelectedFiles()

    def shutdown(self) -> None:
        """Wait cleanly for any background CSV reader before the window closes."""
        workers = list(self._staleWorkers)
        if self._worker is not None:
            workers.append(self._worker)
        for worker in workers:
            if worker.isRunning():
                worker.wait(appConfig.workerStopWaitMs)

    # ---- buttons ----

    def onOpenFilesClicked(self) -> None:
        folder = self._logFolderProvider()
        startDir = str(folder) if folder.is_dir() else ""
        chosen, _ = QFileDialog.getOpenFileNames(
            self, "Open Log Files", startDir, "CSV files (*.csv)"
        )
        if not chosen:
            return
        self.addExternalFiles([Path(p) for p in chosen])

    def addExternalFiles(self, paths: list[Path]) -> None:
        """Add external CSV files to the list and check them (also used by tests)."""
        existingByKey: dict[Path, QListWidgetItem] = {}
        for row in range(self.fileList.count()):
            item = self.fileList.item(row)
            fileItem: LogFileItem = item.data(Qt.ItemDataRole.UserRole)
            existingByKey[self._pathKey(fileItem.path)] = item

        self.fileList.blockSignals(True)
        try:
            for path in paths:
                key = self._pathKey(path)
                if key in existingByKey:
                    existingByKey[key].setCheckState(Qt.CheckState.Checked)
                else:
                    fileItem = makeExternalFileItem(path)
                    self._externalItems.append(fileItem)
                    listItem = self._addListItem(fileItem, checked=True)
                    existingByKey[key] = listItem
        finally:
            self.fileList.blockSignals(False)

        self._loadSelectedFiles()

    def onRefreshClicked(self) -> None:
        self._initialized = True
        self.refreshFileList(autoSelectLatest=False)

    def onSelectAllClicked(self) -> None:
        self._setAllCheckStates(Qt.CheckState.Checked)

    def onClearClicked(self) -> None:
        self._setAllCheckStates(Qt.CheckState.Unchecked)

    # ---- selection & background loading ----

    def checkedPaths(self) -> list[Path]:
        paths: list[Path] = []
        for row in range(self.fileList.count()):
            item = self.fileList.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                fileItem: LogFileItem = item.data(Qt.ItemDataRole.UserRole)
                paths.append(fileItem.path)
        return paths

    def _setAllCheckStates(self, state: Qt.CheckState) -> None:
        self.fileList.blockSignals(True)
        try:
            for row in range(self.fileList.count()):
                self.fileList.item(row).setCheckState(state)
        finally:
            self.fileList.blockSignals(False)
        self._loadSelectedFiles()

    def _addListItem(self, fileItem: LogFileItem, checked: bool) -> QListWidgetItem:
        listItem = QListWidgetItem(fileItem.label)
        listItem.setFlags(
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsUserCheckable
        )
        listItem.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        listItem.setData(Qt.ItemDataRole.UserRole, fileItem)
        listItem.setToolTip(f"{fileItem.path}\n{formatFileSize(fileItem.sizeBytes)}")
        self.fileList.addItem(listItem)
        return listItem

    def _onItemChanged(self, _item: QListWidgetItem) -> None:
        self._loadSelectedFiles()

    def _loadSelectedFiles(self) -> None:
        self._requestId += 1
        requestId = self._requestId
        paths = self.checkedPaths()
        if not paths:
            self.chart.clear()
            self.summaryLabel.setText(emptySummary)
            return

        dropoutsFile = dropoutHistoryService.dropoutsFilePath(self._logFolderProvider())
        self.summaryLabel.setText(loadingSummary)

        if self._worker is not None:
            self._staleWorkers.append(self._worker)
            self._worker = None

        worker = LogReviewWorker(paths, dropoutsFile, requestId, parent=self)
        worker.loaded.connect(self._onLoaded)
        worker.failed.connect(self._onFailed)
        worker.finished.connect(lambda w=worker: self._onWorkerFinished(w))
        self._worker = worker
        worker.start()

    def _onLoaded(self, requestId: int, data: LogReviewData) -> None:
        if requestId != self._requestId:
            return  # superseded by a newer selection
        self.chart.setData(data)
        self.summaryLabel.setText(formatSummary(data))

    def _onFailed(self, requestId: int, errorMessage: str) -> None:
        if requestId != self._requestId:
            return
        self.chart.clear()
        self.summaryLabel.setText("Could not load the selected log files.")
        self.reportError("Logs Review", f"Could not read the selected log files.\n\n{errorMessage}")

    def _onWorkerFinished(self, worker: LogReviewWorker) -> None:
        if self._worker is worker:
            self._worker = None
        if worker in self._staleWorkers:
            self._staleWorkers.remove(worker)
        worker.deleteLater()

    @staticmethod
    def _pathKey(path: Path) -> Path:
        try:
            return path.resolve()
        except OSError:
            return path
