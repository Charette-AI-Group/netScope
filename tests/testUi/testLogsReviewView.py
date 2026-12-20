"""Tests for the Logs Review tab, chart, file list and zoom controls."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pyqtgraph as pg
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette

from netScope.models.dropout import Dropout
from netScope.models.probeResult import ProbeResult
from netScope.services import logFolderService
from netScope.services.dropoutLogService import DropoutLog
from netScope.services.measurementLogService import MeasurementLog
from netScope.ui.logsReview.logsReviewView import LogsReviewView
from netScope.ui.mainWindow import MainWindow
from netScope.ui.widgets.chartZoomBar import (
    resetZoomedStyle,
    zoomedDarkBackground,
    zoomedLightBackground,
)


def writeSampleDay(folder: Path, day: datetime, rounds: int = 15) -> Path:
    log = MeasurementLog(folder)
    for step in range(rounds):
        when = day + timedelta(seconds=step * 2)
        ping = 250.0 if step == 2 else 20.0
        log.writeRound(
            [
                ProbeResult(when, "Router", "192.168.0.1", True, 2.0),
                ProbeResult(when, "Cloudflare", "1.1.1.1", True, ping),
                ProbeResult(when, "Google", "8.8.8.8", True, 24.0),
            ]
        )
    return folder / f"netScope-{day.date().isoformat()}.csv"


def waitUntilLoaded(qtbot, view: LogsReviewView) -> None:
    qtbot.waitUntil(
        lambda: view._worker is None and view.summaryLabel.text() != "Loading...",
        timeout=5000,
    )


def setChartTheme(view: LogsReviewView, dark: bool) -> None:
    palette = QPalette(view.chart.palette())
    palette.setColor(QPalette.ColorRole.Base, QColor("#1e1e1e" if dark else "#ffffff"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#e0e0e0" if dark else "#000000"))
    view.chart.setPalette(palette)
    view.chart.applyColors()


def chartBg(view: LogsReviewView) -> str:
    return view.chart.plotWidget.backgroundBrush().color().name()


def testMainWindowHasLogsReviewAsThirdTab(qtbot, tmp_path: Path) -> None:
    logFolderService.saveLogFolder(tmp_path)
    writeSampleDay(tmp_path, datetime(2026, 12, 19, 9, 0, 0))
    window = MainWindow()
    qtbot.addWidget(window)

    assert window.mainTabs.count() == 3
    assert window.mainTabs.tabText(2) == "Logs Review"
    assert window.mainTabs.widget(2) is window.logsReviewView

    window.mainTabs.setCurrentIndex(2)
    waitUntilLoaded(qtbot, window.logsReviewView)
    assert window.logsReviewView.chart.pointCount("Router") == 15
    window.close()


def testFileListPopulatesNewestFirstAndAutoSelectsLatest(qtbot, tmp_path: Path) -> None:
    writeSampleDay(tmp_path, datetime(2026, 12, 18, 9, 0, 0), rounds=5)
    writeSampleDay(tmp_path, datetime(2026, 12, 19, 9, 0, 0), rounds=7)
    dropouts = DropoutLog(tmp_path)
    dStart = datetime(2026, 12, 19, 9, 0, 4)
    dropouts.writeDropout(Dropout(dStart, dStart + timedelta(seconds=6), 3, 3, 3))

    view = LogsReviewView(logFolderProvider=lambda: tmp_path)
    qtbot.addWidget(view)
    view.ensureLoaded()
    waitUntilLoaded(qtbot, view)

    labels = [view.fileList.item(i).text() for i in range(view.fileList.count())]
    assert labels == ["2026-12-19", "2026-12-18"]
    assert view.fileList.item(0).checkState() == Qt.CheckState.Checked
    assert view.fileList.item(1).checkState() == Qt.CheckState.Unchecked
    assert view.chart.pointCount("Router") == 7
    assert view.chart.bandCount() == 1
    assert "1 file" in view.summaryLabel.text()
    assert "1 dropout" in view.summaryLabel.text()
    view.shutdown()


def testCheckingMultipleFilesSelectAllAndClear(qtbot, tmp_path: Path) -> None:
    writeSampleDay(tmp_path, datetime(2026, 12, 18, 9, 0, 0), rounds=5)
    writeSampleDay(tmp_path, datetime(2026, 12, 19, 9, 0, 0), rounds=7)

    view = LogsReviewView(logFolderProvider=lambda: tmp_path)
    qtbot.addWidget(view)
    view.ensureLoaded()
    waitUntilLoaded(qtbot, view)

    view.selectAllButton.click()
    waitUntilLoaded(qtbot, view)
    # 5 + 7 points + 1 NaN gap point between days = 13
    assert view.chart.pointCount("Router") == 13
    assert "2 files" in view.summaryLabel.text()

    view.clearButton.click()
    assert view.chart.pointCount("Router") == 0
    assert view.summaryLabel.text() == "Select one or more log files to graph."

    view.refreshButton.click()
    assert view.fileList.count() == 2
    view.shutdown()


def testZoomControlsAndGreenTintInLightAndDarkThemes(qtbot, tmp_path: Path) -> None:
    day = datetime(2026, 12, 19, 9, 0, 0)
    writeSampleDay(tmp_path, day, rounds=20)

    view = LogsReviewView(logFolderProvider=lambda: tmp_path)
    qtbot.addWidget(view)
    view.resize(1000, 500)
    view.show()
    view.ensureLoaded()
    waitUntilLoaded(qtbot, view)

    bar = view.chart.zoomBar
    assert bar.widgetsInOrder() == [
        bar.resetZoomButton,
        bar.zoomInButton,
        bar.zoomOutButton,
        bar.panButton,
    ]
    assert bar.zoomInButton.isChecked()
    assert view.chart.zoom.mouseMode() == pg.ViewBox.RectMode

    fullLow, fullHigh = view.chart.plotItem.viewRange()[0]
    fullSpan = fullHigh - fullLow
    assert fullSpan >= 38.0

    # Switch to Pan and back to Zoom In
    bar.panButton.click()
    assert view.chart.zoom.mouseMode() == pg.ViewBox.PanMode
    bar.zoomInButton.click()
    assert view.chart.zoom.mouseMode() == pg.ViewBox.RectMode

    # Zoom into a narrower span, then check green Reset Zoom + light/dark background tint
    setChartTheme(view, dark=False)
    assert chartBg(view) == "#ffffff"

    view.chart.plotItem.setXRange(fullLow + 5, fullLow + 15, padding=0)
    view.chart.plotItem.getViewBox().sigRangeChangedManually.emit([True, False])
    assert view.chart.zoom.isZoomed
    assert bar.resetZoomButton.styleSheet() == resetZoomedStyle
    assert chartBg(view) == zoomedLightBackground

    # Theme switch while zoomed keeps the dark zoomed tint
    setChartTheme(view, dark=True)
    assert chartBg(view) == zoomedDarkBackground

    # Zoom Out widens X by 1.5x
    beforeOut = view.chart.plotItem.viewRange()[0]
    bar.zoomOutButton.click()
    afterOut = view.chart.plotItem.viewRange()[0]
    assert (afterOut[1] - afterOut[0]) == pytest.approx((beforeOut[1] - beforeOut[0]) * 1.5)

    # Reset Zoom restores full loaded span and normal background
    bar.resetZoomButton.click()
    assert not view.chart.zoom.isZoomed
    assert bar.resetZoomButton.styleSheet() == ""
    assert chartBg(view) == "#1e1e1e"
    resetLow, resetHigh = view.chart.plotItem.viewRange()[0]
    assert (resetHigh - resetLow) == pytest.approx(fullSpan, abs=0.5)
    view.shutdown()
