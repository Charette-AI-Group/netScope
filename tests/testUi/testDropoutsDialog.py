"""Tests for the Dropouts window."""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtWidgets import QHeaderView

from netScope.models.dropout import Dropout
from netScope.services import dropoutHistoryService
from netScope.services.dropoutLogService import DropoutLog
from netScope.ui.dropouts.dropoutsDialog import (
    DropoutsDialog,
    emptyAllText,
    emptyRangeText,
    formatDuration,
    readFailedText,
)

now = datetime.now().replace(microsecond=0) - timedelta(seconds=1)


def addDropout(folder, start: datetime, seconds: float | None, routerOk: bool = True) -> None:
    log = DropoutLog(folder)
    log.writeDropout(Dropout(start))
    if seconds is not None:
        end = start + timedelta(seconds=seconds)
        log.writeDropout(Dropout(start, end, 2, 2 if routerOk else 0, 2))


def makeDialog(qtbot, folder) -> DropoutsDialog:
    dialog = DropoutsDialog(folderProvider=lambda: folder)
    qtbot.addWidget(dialog)
    return dialog


def cellTexts(dialog: DropoutsDialog, row: int) -> list[str]:
    return [dialog.table.item(row, column).text() for column in range(dialog.table.columnCount())]


def testTheWindowLooksRight(qtbot, tmp_path) -> None:
    dialog = makeDialog(qtbot, tmp_path)

    assert dialog.windowTitle() == "Dropouts"
    assert not dialog.isModal()
    headers = [dialog.table.horizontalHeaderItem(c).text() for c in range(6)]
    assert headers == ["Start Time", "End Time", "Duration", "Network", "Router Answering", "Note"]
    assert dialog.currentRange == "All Time"
    assert dialog.table.alternatingRowColors()
    assert dialog.refreshButton.text() == "Refresh" and dialog.closeButton.text() == "Close"


def testNoFileShowsTheEmptyMessage(qtbot, tmp_path) -> None:
    dialog = makeDialog(qtbot, tmp_path)

    assert dialog.table.rowCount() == 0
    assert dialog.summaryLabel.text() == emptyAllText


def testPairedRecordsAreShownNewestFirst(qtbot, tmp_path) -> None:
    addDropout(tmp_path, now - timedelta(hours=2), 4.0, routerOk=True)
    addDropout(tmp_path, now - timedelta(minutes=5), 72.0, routerOk=False)

    dialog = makeDialog(qtbot, tmp_path)

    assert dialog.table.rowCount() == 2
    newest = cellTexts(dialog, 0)
    assert newest[0] == (now - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
    assert newest[2:5] == ["1 min 12 s", "", "No"]
    assert cellTexts(dialog, 1)[2:5] == ["4.0 s", "", "Yes"]
    assert dialog.summaryLabel.text() == (
        "2 dropouts \u2014 Total offline: 1 min 16 s (Router answered: 1, Router down: 1)"
    )


def testAnUnfinishedDropoutHasNoEnd(qtbot, tmp_path) -> None:
    addDropout(tmp_path, now, None)

    dialog = makeDialog(qtbot, tmp_path)

    row = cellTexts(dialog, 0)
    assert row[1] == "" and row[2] == ""
    assert row[5] == dropoutHistoryService.noEndNote
    assert dialog.summaryLabel.text().startswith("1 dropout \u2014")


def testTheFilterChangesTheRows(qtbot, tmp_path) -> None:
    addDropout(tmp_path, now, 2.0)
    addDropout(tmp_path, now - timedelta(days=3), 2.0)
    addDropout(tmp_path, now - timedelta(days=30), 2.0)
    dialog = makeDialog(qtbot, tmp_path)
    assert dialog.table.rowCount() == 3

    dialog.rangeCombo.setCurrentText("Last 7 Days")
    assert dialog.table.rowCount() == 2

    dialog.rangeCombo.setCurrentText("Today")
    assert dialog.table.rowCount() == 1


def testAnEmptyRangeSaysSo(qtbot, tmp_path) -> None:
    addDropout(tmp_path, now - timedelta(days=30), 2.0)
    dialog = makeDialog(qtbot, tmp_path)

    dialog.rangeCombo.setCurrentText("Today")

    assert dialog.table.rowCount() == 0
    assert dialog.summaryLabel.text() == emptyRangeText


def testRefreshReadsTheFileAgain(qtbot, tmp_path) -> None:
    dialog = makeDialog(qtbot, tmp_path)
    assert dialog.table.rowCount() == 0

    addDropout(tmp_path, now, 2.0)
    dialog.refreshButton.click()

    assert dialog.table.rowCount() == 1


def testAReadFailureIsReported(qtbot, tmp_path, monkeypatch) -> None:
    def failing(*args, **kwargs):
        raise PermissionError("Access is denied")

    monkeypatch.setattr(dropoutHistoryService, "readDropouts", failing)
    dialog = makeDialog(qtbot, tmp_path)
    errors: list[tuple[str, str]] = []
    dialog.errorMessage.connect(lambda title, text: errors.append((title, text)))

    dialog.refresh()

    assert dialog.summaryLabel.text() == readFailedText
    assert len(errors) == 1
    assert errors[0][0] == "Dropouts" and "Access is denied" in errors[0][1]


def testTheTableCannotBeEdited(qtbot, tmp_path) -> None:
    dialog = makeDialog(qtbot, tmp_path)

    assert dialog.table.editTriggers() == dialog.table.EditTrigger.NoEditTriggers


def testDurationsAreEasyToRead() -> None:
    assert formatDuration(None) == ""
    assert formatDuration(4) == "4.0 s"
    assert formatDuration(59.94) == "59.9 s"
    assert formatDuration(72) == "1 min 12 s"
    assert formatDuration(7500) == "2 h 5 min"


def testColumnsAreWideEnoughAndUserResizable(qtbot, tmp_path) -> None:
    dialog = makeDialog(qtbot, tmp_path)
    header = dialog.table.horizontalHeader()

    for column in range(dialog.table.columnCount()):
        assert header.sectionResizeMode(column) == QHeaderView.ResizeMode.Interactive
    assert header.stretchLastSection()

    timestampWidth = dialog.table.fontMetrics().horizontalAdvance("2026-12-18 23:59:59")
    assert dialog.table.columnWidth(0) > timestampWidth
    assert dialog.table.columnWidth(1) > timestampWidth
    networkColumn = 3
    assert dialog.table.horizontalHeaderItem(networkColumn).text() == "Network"
    assert dialog.table.columnWidth(networkColumn) > dialog.table.fontMetrics().horizontalAdvance(
        "NemoStarlink"
    )


def testTheNetworkColumnShowsTheNetwork(qtbot, tmp_path) -> None:
    log = DropoutLog(tmp_path)
    log.writeDropout(Dropout(now, networkName="NemoStarlink"))
    log.writeDropout(Dropout(now, now + timedelta(seconds=3), 2, 2, 2, networkName="NemoStarlink"))

    dialog = makeDialog(qtbot, tmp_path)

    assert cellTexts(dialog, 0)[3] == "NemoStarlink"
