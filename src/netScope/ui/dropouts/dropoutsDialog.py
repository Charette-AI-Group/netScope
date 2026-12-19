"""The Dropouts window: a list of every dropout, with a time filter and totals."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from netScope.models.dropoutRecord import DropoutRecord, DropoutSummary
from netScope.services import dropoutHistoryService, logFolderService

logger = logging.getLogger(__name__)

dialogTitle = "Dropouts"
tableColumns = ("Start Time", "End Time", "Duration", "Network", "Router Answering", "Note")
emptyAllText = "No dropouts recorded yet."
emptyRangeText = "No dropouts in this time range."
readFailedText = "Could not read the dropouts file."

# Wide enough for full timestamps and labels with room on both sides.
columnPadding = 28
widestText = {
    0: "2026-12-18 23:59:59",
    1: "2026-12-18 23:59:59",
    2: "59 min 59 s",
    3: "NemoStarlink",
    4: "Router Answering",
}


def formatDuration(seconds: float | None) -> str:
    """4.0 s, 1 min 12 s, 2 h 5 min - or empty when unknown."""
    if seconds is None:
        return ""
    if seconds < 60:
        return f"{seconds:.1f} s"
    whole = round(seconds)
    if whole < 3600:
        return f"{whole // 60} min {whole % 60} s"
    return f"{whole // 3600} h {whole % 3600 // 60} min"


def formatTime(moment: datetime | None) -> str:
    return "" if moment is None else moment.strftime("%Y-%m-%d %H:%M:%S")


def summaryText(summary: DropoutSummary, rangeName: str) -> str:
    """For example: 12 dropouts \u2014 Total offline: 1 min 14 s (Router answered: 10, ...)"""
    if summary.count == 0:
        return emptyAllText if rangeName == dropoutHistoryService.rangeAllTime else emptyRangeText
    noun = "dropout" if summary.count == 1 else "dropouts"
    return (
        f"{summary.count} {noun} \u2014 Total offline: {formatDuration(summary.totalSeconds)}"
        f" (Router answered: {summary.routerAnsweredCount},"
        f" Router down: {summary.routerDownCount})"
    )


class DropoutsDialog(QDialog):
    """Non-modal window. Reads the history through dropoutHistoryService."""

    # A failure, as (title, whole message). The monitor sends it to the error dialog.
    errorMessage = Signal(str, str)

    def __init__(
        self,
        folderProvider: Callable[[], Path] = logFolderService.loadLogFolder,
        activeStartProvider: Callable[[], datetime | None] = lambda: None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._folderProvider = folderProvider
        self._activeStartProvider = activeStartProvider
        self._records: list[DropoutRecord] = []
        self.setWindowTitle(dialogTitle)
        self.setModal(False)
        self.resize(920, 440)

        self.rangeCombo = QComboBox()
        self.rangeCombo.setObjectName("rangeCombo")
        self.rangeCombo.addItems(list(dropoutHistoryService.timeRanges))
        self.rangeCombo.setCurrentText(dropoutHistoryService.rangeAllTime)
        self.rangeCombo.currentTextChanged.connect(self.showRecords)
        self.summaryLabel = QLabel()
        self.summaryLabel.setObjectName("summaryLabel")
        self.table = self._buildTable()
        self.refreshButton = QPushButton("Refresh")
        self.refreshButton.setObjectName("refreshButton")
        self.refreshButton.clicked.connect(self.refresh)
        self.closeButton = QPushButton("Close")
        self.closeButton.setObjectName("closeButton")
        self.closeButton.clicked.connect(self.close)

        topRow = QHBoxLayout()
        topRow.addWidget(QLabel("Show:"))
        topRow.addWidget(self.rangeCombo)
        topRow.addSpacing(12)
        topRow.addWidget(self.summaryLabel, stretch=1)
        bottomRow = QHBoxLayout()
        bottomRow.addStretch()
        bottomRow.addWidget(self.refreshButton)
        bottomRow.addWidget(self.closeButton)
        layout = QVBoxLayout(self)
        layout.addLayout(topRow)
        layout.addWidget(self.table, stretch=1)
        layout.addLayout(bottomRow)
        self.refresh()

    def _buildTable(self) -> QTableWidget:
        table = QTableWidget(0, len(tableColumns))
        table.setObjectName("dropoutsTable")
        table.setHorizontalHeaderLabels(list(tableColumns))
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        header = table.horizontalHeader()
        for column in range(len(tableColumns)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        self._sizeDefaultColumns(table)
        return table

    def _sizeDefaultColumns(self, table: QTableWidget) -> None:
        cellMetrics = table.fontMetrics()
        headerMetrics = table.horizontalHeader().fontMetrics()
        for column, sample in widestText.items():
            width = max(
                cellMetrics.horizontalAdvance(sample),
                headerMetrics.horizontalAdvance(tableColumns[column]),
            )
            table.setColumnWidth(column, width + columnPadding)

    @property
    def currentRange(self) -> str:
        return self.rangeCombo.currentText()

    def refresh(self) -> None:
        """Read the file again and show it with the current filter."""
        folder = self._folderProvider()
        try:
            self._records = dropoutHistoryService.readDropouts(folder, self._activeStartProvider())
        except OSError as error:
            logger.warning("Could not read the dropouts file in %s: %s", folder, error)
            self._records = []
            self.showRecords()
            self.summaryLabel.setText(readFailedText)
            self.errorMessage.emit(
                dialogTitle,
                f"{readFailedText}\n\n{dropoutHistoryService.dropoutsFilePath(folder)}\n\n{error}",
            )
            return
        self.showRecords()

    def showRecords(self, *_args: object) -> None:
        """Fill the table and the totals from what was read, using the chosen range."""
        shown = dropoutHistoryService.filterByRange(self._records, self.currentRange)
        self._fillTable(shown)
        summary = dropoutHistoryService.summarize(shown)
        self.summaryLabel.setText(summaryText(summary, self.currentRange))

    def _fillTable(self, records: Sequence[DropoutRecord]) -> None:
        self.table.setRowCount(len(records))
        for row, record in enumerate(records):
            values = (
                formatTime(record.start),
                formatTime(record.end),
                formatDuration(record.durationSeconds),
                record.networkName,
                record.routerAnswering,
                record.note,
            )
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
