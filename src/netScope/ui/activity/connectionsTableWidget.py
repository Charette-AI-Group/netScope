"""The Active Connections table: which programs are talking to which addresses."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from netScope.models.connectionEntry import ConnectionEntry

tableColumns = ("Program", "Destination", "Port", "Protocol", "Count", "Receiving", "Sending")
headerText = "Active Connections"
detailedHeaderSuffix = " — Detailed Speeds"

# Columns that need explicit width + padding so values never elide on the Windows style.
columnPadding = 28
widestText = {
    2: "65535",
    3: "Protocol",
    4: "Count",
    5: "99,999 Kbps",
    6: "99,999 Kbps",
}
rightAlignedColumns = (2, 4, 5, 6)
speedColumns = (5, 6)


def destinationText(entry: ConnectionEntry) -> str:
    """ "hostname (ip)" when the name is known, otherwise just the address."""
    if entry.remoteHost and entry.remoteHost != entry.remoteIp:
        return f"{entry.remoteHost} ({entry.remoteIp})"
    return entry.remoteIp


def formatSpeedKbps(value: float | None) -> str:
    """Format a speed in Kbps cleanly, matching the Activity Monitoring summary line."""
    if value is None:
        return ""
    if value >= 1000:
        return f"{value:,.0f} Kbps"
    return f"{value:,.1f} Kbps"


def _sortDetailedEntries(entries: Sequence[ConnectionEntry]) -> list[ConnectionEntry]:
    return sorted(
        entries,
        key=lambda e: (
            -((e.receivingKbps or 0.0) + (e.sendingKbps or 0.0)),
            e.programName.lower(),
            (e.remoteHost or e.remoteIp).lower(),
            e.remotePort,
            e.protocol,
        ),
    )


class ConnectionsTableWidget(QWidget):
    """A heading and a read-only table of the connections."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._detailedSpeedsEnabled = False
        self._entryCount = 0

        self.headerLabel = QLabel()
        self.headerLabel.setObjectName("connectionsHeaderLabel")
        self.table = QTableWidget(0, len(tableColumns))
        self.table.setObjectName("connectionsTable")
        self.table.setHorizontalHeaderLabels(list(tableColumns))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        # Not ResizeToContents: on the Windows style that makes these columns too
        # narrow, and a port like 8009 is shown as "8...".
        for column in widestText:
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
        self._applySpeedColumnVisibility()
        self.fitNarrowColumns()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.headerLabel)
        layout.addWidget(self.table, stretch=1)
        self.setEntries([])

    @property
    def detailedSpeedsEnabled(self) -> bool:
        return self._detailedSpeedsEnabled

    def setDetailedSpeedsEnabled(self, enabled: bool) -> None:
        """Show or hide the Receiving and Sending speed columns."""
        self._detailedSpeedsEnabled = bool(enabled)
        self._applySpeedColumnVisibility()
        self._updateHeader()
        self.fitNarrowColumns()

    def _applySpeedColumnVisibility(self) -> None:
        for column in speedColumns:
            self.table.setColumnHidden(column, not self._detailedSpeedsEnabled)

    def _updateHeader(self) -> None:
        suffix = detailedHeaderSuffix if self._detailedSpeedsEnabled else ""
        self.headerLabel.setText(f"{headerText} ({self._entryCount}){suffix}")

    def fitNarrowColumns(self) -> None:
        """Make Port, Protocol, Count and speed columns wide enough, never smaller."""
        metrics = self.table.fontMetrics()
        for column, text in widestText.items():
            if self.table.isColumnHidden(column):
                continue
            needed = metrics.horizontalAdvance(text) + columnPadding
            for row in range(self.table.rowCount()):
                item = self.table.item(row, column)
                if item is not None:
                    needed = max(needed, metrics.horizontalAdvance(item.text()) + columnPadding)
            if self.table.columnWidth(column) < needed:
                self.table.setColumnWidth(column, needed)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.ApplicationFontChange):
            self.fitNarrowColumns()

    def rowCount(self) -> int:
        return self.table.rowCount()

    def setEntries(self, entries: Sequence[ConnectionEntry]) -> None:
        """Show a new list, keeping the scroll position so reading is not disturbed."""
        ordered = _sortDetailedEntries(entries) if self._detailedSpeedsEnabled else list(entries)
        scrollBar = self.table.verticalScrollBar()
        scrollPosition = scrollBar.value()
        self.table.setRowCount(len(ordered))
        for row, entry in enumerate(ordered):
            recvValue = entry.receivingKbps if entry.receivingKbps is not None else 0.0
            sendValue = entry.sendingKbps if entry.sendingKbps is not None else 0.0
            values = (
                entry.programName,
                destinationText(entry),
                str(entry.remotePort),
                entry.protocol,
                str(entry.connectionCount),
                formatSpeedKbps(recvValue) if self._detailedSpeedsEnabled else "",
                formatSpeedKbps(sendValue) if self._detailedSpeedsEnabled else "",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column in rightAlignedColumns:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.table.setItem(row, column, item)
        scrollBar.setValue(min(scrollPosition, scrollBar.maximum()))
        self._entryCount = len(ordered)
        self._updateHeader()
        self.fitNarrowColumns()

    def clear(self) -> None:
        self.setEntries([])
