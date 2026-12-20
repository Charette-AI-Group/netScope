"""Tests for zoom, pan and Reset Zoom on the three live charts (time axis only)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pyqtgraph as pg
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from netScope.models.probeResult import ProbeResult
from netScope.models.trafficSample import TrafficSample
from netScope.ui.activity.trafficChartsWidget import TrafficChartsWidget
from netScope.ui.monitor.liveChartWidget import LiveChartWidget

base = datetime(2026, 12, 18, 8, 0, 0)


def pingValue(second: int) -> float:
    """A high peak early on, then low values, so Y fitting can be checked."""
    return 300.0 if second < 60 else 20.0


def fillPingChart(chart: LiveChartWidget, seconds: int = 300, step: int = 2) -> None:
    for second in range(0, seconds + 1, step):
        time = base + timedelta(seconds=second)
        chart.addRound(
            [
                ProbeResult(time, "Router", "192.168.0.1", True, 2.0),
                ProbeResult(time, "Cloudflare", "1.1.1.1", True, pingValue(second)),
                ProbeResult(time, "Google", "8.8.8.8", True, 22.0),
            ]
        )


def fillTrafficCharts(charts: TrafficChartsWidget, seconds: int = 300, step: int = 2) -> None:
    for second in range(0, seconds + 1, step):
        receive = 1000.0 if second < 60 else 100.0
        charts.addSample(
            TrafficSample(
                base + timedelta(seconds=second), "Wi-Fi", receive, 20.0, 0, 0, receive, 20.0
            )
        )


def addPingRound(chart: LiveChartWidget, second: int) -> None:
    time = base + timedelta(seconds=second)
    chart.addRound([ProbeResult(time, "Router", "192.168.0.1", True, 3.0)])


def xRange(plot) -> tuple[float, float]:
    low, high = plot.viewRange()[0]
    return (low, high)


def yRange(plot) -> tuple[float, float]:
    low, high = plot.viewRange()[1]
    return (low, high)


def span(viewRange: tuple[float, float]) -> float:
    return viewRange[1] - viewRange[0]


def dragSelect(viewport, startX: int, endX: int, y: int = 150) -> None:
    """Drag with the left button from startX to endX, like a Zoom In selection."""
    noKey = Qt.KeyboardModifier.NoModifier
    left = Qt.MouseButton.LeftButton
    QTest.mousePress(viewport, left, noKey, QPoint(startX, y))
    QTest.mouseMove(viewport, QPoint((startX + endX) // 2, y + 40))
    QTest.mouseMove(viewport, QPoint(endX, y + 80))
    QTest.mouseRelease(viewport, left, noKey, QPoint(endX, y + 80))


def selectLateTime(chart, viewport, y: int = 150) -> None:
    """Zoom In on the right part of the chart, well after the early peak."""
    chart.zoom.bar.zoomInButton.click()
    dragSelect(viewport, 560, 720, y)


@pytest.fixture
def pingChart(qtbot) -> LiveChartWidget:
    chart = LiveChartWidget()
    qtbot.addWidget(chart)
    chart.resize(800, 400)
    chart.show()
    qtbot.waitExposed(chart)
    fillPingChart(chart)
    return chart


@pytest.fixture
def trafficCharts(qtbot) -> TrafficChartsWidget:
    charts = TrafficChartsWidget()
    qtbot.addWidget(charts)
    charts.resize(800, 500)
    charts.show()
    qtbot.waitExposed(charts)
    fillTrafficCharts(charts)
    return charts


# ---- the zoom bar ----


def testTheBarOrderIsResetZoomInZoomOutPan(pingChart) -> None:
    bar = pingChart.zoom.bar

    assert bar.widgetsInOrder() == [
        bar.resetZoomButton,
        bar.zoomInButton,
        bar.zoomOutButton,
        bar.panButton,
    ]
    assert [w.text() for w in bar.widgetsInOrder()] == [
        "Reset Zoom",
        "Zoom In",
        "Zoom Out",
        "Pan",
    ]
    # No stretch inside the bar: the tab right-aligns the whole bar on its button row.
    assert bar.layout().count() == 4
    assert not hasattr(bar, "statusLabel")


def testTheBarStartsInZoomInMode(pingChart, trafficCharts) -> None:
    bar = pingChart.zoom.bar

    assert bar.zoomInButton.isChecked()
    assert not bar.panButton.isChecked()
    assert pingChart.zoom.mouseMode() == pg.ViewBox.RectMode
    for plot in (trafficCharts.receivePlot, trafficCharts.sendPlot):
        assert plot.getViewBox().state["mouseMode"] == pg.ViewBox.RectMode
    assert "QPushButton:checked" in bar.zoomInButton.styleSheet()
    assert "QPushButton:checked" in bar.panButton.styleSheet()
    assert not pingChart.plotItem.getViewBox().menuEnabled()


def testTheMouseOnlyMovesTheTimeAxis(pingChart, trafficCharts) -> None:
    plots = [pingChart.plotItem, trafficCharts.receivePlot, trafficCharts.sendPlot]

    for plot in plots:
        assert plot.getViewBox().mouseEnabled() == [True, False]


def testPanAndZoomInAreExclusiveAndSwitchTheMouseMode(pingChart) -> None:
    bar = pingChart.zoom.bar
    viewBox = pingChart.plotItem.getViewBox()

    bar.zoomInButton.click()
    assert viewBox.state["mouseMode"] == pg.ViewBox.RectMode
    assert bar.zoomInButton.isChecked() and not bar.panButton.isChecked()
    assert not pingChart.zoom.isZoomed  # choosing the tool does not zoom yet

    bar.panButton.click()
    assert viewBox.state["mouseMode"] == pg.ViewBox.PanMode
    assert bar.panButton.isChecked() and not bar.zoomInButton.isChecked()


def testTheTrafficBarSwitchesBothCharts(trafficCharts) -> None:
    trafficCharts.zoom.bar.panButton.click()
    trafficCharts.zoom.bar.zoomInButton.click()

    for plot in (trafficCharts.receivePlot, trafficCharts.sendPlot):
        assert plot.getViewBox().state["mouseMode"] == pg.ViewBox.RectMode
        assert plot.getViewBox().mouseEnabled() == [True, False]


# ---- Zoom In by mouse selection ----


def testZoomInSelectionZoomsTheTimeAxisAndFitsY(pingChart) -> None:
    before = span(xRange(pingChart.plotItem))
    assert yRange(pingChart.plotItem)[1] >= 300

    selectLateTime(pingChart, pingChart.plotWidget.viewport())

    left, right = xRange(pingChart.plotItem)
    assert right - left < before * 0.5
    assert left > pingChart._latest - 200  # the early peak is outside the selection
    assert pingChart.zoom.isZoomed
    low, high = yRange(pingChart.plotItem)
    assert low == 0
    assert 22 <= high < 100  # Y fits the visible curves, not the old peak


def testTheSelectionBandCoversTheFullHeight(pingChart) -> None:
    pingChart.zoom.bar.zoomInButton.click()
    viewBox = pingChart.plotItem.getViewBox()
    viewport = pingChart.plotWidget.viewport()
    left = Qt.MouseButton.LeftButton
    noKey = Qt.KeyboardModifier.NoModifier

    QTest.mousePress(viewport, left, noKey, QPoint(400, 120))
    QTest.mouseMove(viewport, QPoint(500, 160))
    QTest.mouseMove(viewport, QPoint(600, 200))
    box = viewBox._rbScaleBox
    band = box.mapRectToScene(box.rect())
    view = viewBox.mapRectToScene(viewBox.boundingRect())
    QTest.mouseRelease(viewport, left, noKey, QPoint(600, 200))

    assert band.top() == pytest.approx(view.top(), abs=1)
    assert band.bottom() == pytest.approx(view.bottom(), abs=1)


def testPanDragMovesOnlyTheTimeAxis(pingChart) -> None:
    pingChart.zoom.bar.panButton.click()
    viewport = pingChart.plotWidget.viewport()
    beforeX = xRange(pingChart.plotItem)
    beforeY = yRange(pingChart.plotItem)

    dragSelect(viewport, 500, 350, 150)

    assert xRange(pingChart.plotItem)[0] == pytest.approx(beforeX[0] + 60, abs=2)
    assert beforeY[1] >= 300
    assert yRange(pingChart.plotItem)[0] == 0
    assert yRange(pingChart.plotItem)[1] < 100  # Y now fits the visible time, without the peak
    assert pingChart.zoom.isZoomed


# ---- Zoom Out ----


def testZoomOutWidensOnlyTheTimeAxisAndEntersZoomedMode(pingChart) -> None:
    selectLateTime(pingChart, pingChart.plotWidget.viewport())
    beforeX = span(xRange(pingChart.plotItem))
    beforeY = yRange(pingChart.plotItem)
    middle = sum(xRange(pingChart.plotItem)) / 2

    pingChart.zoom.bar.zoomOutButton.click()

    low, high = xRange(pingChart.plotItem)
    assert high - low == pytest.approx(beforeX * 1.5)
    assert (low + high) / 2 == pytest.approx(middle)
    assert yRange(pingChart.plotItem) == pytest.approx(beforeY)
    assert pingChart.zoom.isZoomed


def testZoomOutStopsAtTheKeptHistory(pingChart) -> None:
    for _ in range(8):
        pingChart.zoom.bar.zoomOutButton.click()

    assert span(xRange(pingChart.plotItem)) == pytest.approx(pingChart.keepSeconds)
    assert pingChart.zoom.isZoomed


# ---- live data while zoomed ----


def testNewRoundsWhileZoomedKeepTheTimeViewButStillDraw(pingChart) -> None:
    selectLateTime(pingChart, pingChart.plotWidget.viewport())
    view = xRange(pingChart.plotItem)
    points = pingChart.pointCount("Router")

    addPingRound(pingChart, 305)
    pingChart.startDropout(base + timedelta(seconds=306))

    assert xRange(pingChart.plotItem) == pytest.approx(view)
    assert pingChart.pointCount("Router") == points + 1
    assert pingChart.bandCount() == 1
    assert pingChart.zoom.isZoomed


def testAManualChangeStopsLiveFollowing(pingChart) -> None:
    pingChart.plotItem.getViewBox().sigRangeChangedManually.emit([True, False])
    assert pingChart.zoom.isZoomed

    pingChart.plotItem.setXRange(0, 10, padding=0)
    addPingRound(pingChart, 305)

    assert xRange(pingChart.plotItem) == (0, 10)


def testLiveUpdatesDoNotLookLikeAManualZoom(pingChart) -> None:
    addPingRound(pingChart, 305)
    pingChart.setWindowMinutes(3)

    assert not pingChart.zoom.isZoomed


# ---- reset ----


def testResetZoomGoesBackToTheFullLiveWindow(pingChart) -> None:
    selectLateTime(pingChart, pingChart.plotWidget.viewport())

    pingChart.zoom.bar.resetZoomButton.click()

    assert not pingChart.zoom.isZoomed
    low, high = xRange(pingChart.plotItem)
    assert high - low == pytest.approx(pingChart.windowSeconds)
    assert high == pytest.approx(pingChart._latest)
    assert yRange(pingChart.plotItem)[0] == 0
    assert yRange(pingChart.plotItem)[1] >= 300

    addPingRound(pingChart, 310)
    assert xRange(pingChart.plotItem)[1] == pytest.approx(pingChart._latest)


def testDoubleClickOnTheChartResetsTheZoom(qtbot, pingChart) -> None:
    selectLateTime(pingChart, pingChart.plotWidget.viewport())
    assert pingChart.zoom.isZoomed

    qtbot.mouseDClick(
        pingChart.plotWidget.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(300, 150)
    )

    assert not pingChart.zoom.isZoomed
    assert span(xRange(pingChart.plotItem)) == pytest.approx(pingChart.windowSeconds)


def testChangingTheTimeWindowLeavesZoomedMode(pingChart) -> None:
    selectLateTime(pingChart, pingChart.plotWidget.viewport())

    pingChart.setWindowMinutes(2)

    assert not pingChart.zoom.isZoomed
    assert span(xRange(pingChart.plotItem)) == pytest.approx(120)


def testClearLeavesZoomedMode(pingChart) -> None:
    pingChart.zoom.zoomOut()

    pingChart.clear()

    assert not pingChart.zoom.isZoomed


# ---- Activity Monitoring: the two charts share the time axis ----


def testTrafficZoomInSelectionZoomsBothChartsInTime(trafficCharts) -> None:
    before = span(xRange(trafficCharts.receivePlot))

    selectLateTime(trafficCharts, trafficCharts.graphics.viewport(), y=350)

    assert xRange(trafficCharts.receivePlot) == pytest.approx(
        xRange(trafficCharts.sendPlot), abs=1
    )
    assert span(xRange(trafficCharts.sendPlot)) < before * 0.5
    assert trafficCharts.zoom.isZoomed
    low, high = yRange(trafficCharts.receivePlot)
    assert low == 0
    assert 100 <= high < 300  # the early 1000 Kbps peak is outside the selection


def testTrafficZoomOutMovesBothChartsTogether(trafficCharts) -> None:
    before = span(xRange(trafficCharts.receivePlot))

    trafficCharts.zoom.zoomOut()

    assert xRange(trafficCharts.receivePlot) == pytest.approx(
        xRange(trafficCharts.sendPlot), abs=1
    )
    assert span(xRange(trafficCharts.sendPlot)) == pytest.approx(before * 1.5)
    assert trafficCharts.zoom.isZoomed


def testPanningOneTrafficChartMovesTheOther(trafficCharts) -> None:
    trafficCharts.sendPlot.getViewBox().translateBy(x=-40)
    trafficCharts.sendPlot.getViewBox().sigRangeChangedManually.emit([True, False])

    assert trafficCharts.zoom.isZoomed
    assert xRange(trafficCharts.receivePlot) == pytest.approx(
        xRange(trafficCharts.sendPlot), abs=1
    )


def testNewTrafficSamplesWhileZoomedKeepTheTimeView(trafficCharts) -> None:
    trafficCharts.zoom.zoomOut()
    receive = xRange(trafficCharts.receivePlot)
    send = xRange(trafficCharts.sendPlot)
    points = trafficCharts.pointCount()

    trafficCharts.addSample(
        TrafficSample(base + timedelta(seconds=305), "Wi-Fi", 500.0, 90.0, 0, 0, 0, 0)
    )

    assert xRange(trafficCharts.receivePlot) == pytest.approx(receive)
    assert xRange(trafficCharts.sendPlot) == pytest.approx(send)
    assert trafficCharts.pointCount() == points + 1
    assert trafficCharts.receiveValues()[-1] == 500.0


def testTrafficResetRestoresBothCharts(trafficCharts) -> None:
    selectLateTime(trafficCharts, trafficCharts.graphics.viewport(), y=350)

    trafficCharts.zoom.bar.resetZoomButton.click()

    assert not trafficCharts.zoom.isZoomed
    for plot in (trafficCharts.receivePlot, trafficCharts.sendPlot):
        low, high = xRange(plot)
        assert high - low == pytest.approx(trafficCharts.windowSeconds)
        assert high == pytest.approx(trafficCharts._latest)
        assert yRange(plot)[0] == 0
    assert yRange(trafficCharts.receivePlot)[1] >= 1000
    assert yRange(trafficCharts.sendPlot)[1] >= 20


def testTrafficDoubleClickResetsBothCharts(qtbot, trafficCharts) -> None:
    trafficCharts.zoom.zoomOut()

    qtbot.mouseDClick(
        trafficCharts.graphics.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(300, 300)
    )

    assert not trafficCharts.zoom.isZoomed
    assert span(xRange(trafficCharts.sendPlot)) == pytest.approx(trafficCharts.windowSeconds)


def testTrafficWindowChangeAndClearLeaveZoomedMode(trafficCharts) -> None:
    trafficCharts.zoom.zoomOut()
    trafficCharts.setWindowMinutes(1)
    assert not trafficCharts.zoom.isZoomed
    assert span(xRange(trafficCharts.receivePlot)) == pytest.approx(60)

    trafficCharts.zoom.zoomOut()
    trafficCharts.clear()
    assert not trafficCharts.zoom.isZoomed


# ---- Reset Zoom turns green while zoomed, like the running Logging button ----


def testResetZoomIsGreenOnlyWhileZoomed(pingChart, trafficCharts) -> None:
    from netScope.ui.widgets.chartZoomBar import resetZoomedStyle

    for chart in (pingChart, trafficCharts):
        button = chart.zoomBar.resetZoomButton
        assert "#2e9e44" not in button.styleSheet()

        chart.zoom.zoomOut()
        assert button.styleSheet() == resetZoomedStyle
        assert "#2e9e44" in button.styleSheet()
        assert chart.zoomBar.zoomInButton.width() > chart.zoomBar.panButton.width()
        assert "#2e9e44" in button.styleSheet()

        chart.zoom.resetZoom()
        assert button.styleSheet() == ""


# ---- zoomed chart background ----


def setTheme(widget, dark: bool) -> None:
    """Give the chart a light or dark theme background, as a theme change would."""
    from PySide6.QtGui import QPalette

    palette = QPalette(widget.palette())
    palette.setColor(QPalette.ColorRole.Base, QColor("#1e1e1e" if dark else "#ffffff"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#e0e0e0" if dark else "#000000"))
    widget.setPalette(palette)
    widget.applyColors()


def backgroundOf(chart) -> str:
    widget = chart.plotWidget if isinstance(chart, LiveChartWidget) else chart.graphics
    return widget.backgroundBrush().color().name()


@pytest.mark.parametrize("dark", [False, True])
def testPingChartBackgroundChangesWhileZoomed(pingChart, dark) -> None:
    setTheme(pingChart, dark)
    normal = "#1e1e1e" if dark else "#ffffff"
    zoomed = "#193022" if dark else "#e4f5e8"
    assert backgroundOf(pingChart) == normal

    pingChart.zoom.zoomOut()
    assert backgroundOf(pingChart) == zoomed

    # Switching the theme while zoomed keeps the zoomed tint of the new theme.
    setTheme(pingChart, not dark)
    assert backgroundOf(pingChart) == ("#e4f5e8" if dark else "#193022")
    setTheme(pingChart, dark)
    assert backgroundOf(pingChart) == zoomed

    pingChart.zoom.bar.resetZoomButton.click()
    assert backgroundOf(pingChart) == normal


@pytest.mark.parametrize("dark", [False, True])
def testTrafficChartsBackgroundChangesWhileZoomed(trafficCharts, dark) -> None:
    setTheme(trafficCharts, dark)
    normal = "#1e1e1e" if dark else "#ffffff"
    zoomed = "#193022" if dark else "#e4f5e8"
    assert backgroundOf(trafficCharts) == normal

    trafficCharts.zoom.zoomOut()
    assert backgroundOf(trafficCharts) == zoomed

    setTheme(trafficCharts, not dark)
    assert backgroundOf(trafficCharts) == ("#e4f5e8" if dark else "#193022")
    setTheme(trafficCharts, dark)
    assert backgroundOf(trafficCharts) == zoomed

    trafficCharts.zoom.resetZoom()
    assert backgroundOf(trafficCharts) == normal


def testBackgroundReturnsToNormalAfterWindowChangeAndClear(pingChart) -> None:
    setTheme(pingChart, False)
    pingChart.zoom.zoomOut()
    pingChart.setWindowMinutes(2)
    assert backgroundOf(pingChart) == "#ffffff"

    pingChart.zoom.zoomOut()
    pingChart.clear()
    assert backgroundOf(pingChart) == "#ffffff"
