"""Two stacked live charts: receiving on top, sending below, like Task Manager.

Light-red bands show when the internet was down, the same as on the Dropouts chart.

Draws only; it never reads the network. Both charts scroll together over the
last few minutes.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QVBoxLayout, QWidget

from netScope import appConfig
from netScope.models.trafficSample import TrafficSample
from netScope.ui.widgets.chartZoomBar import ChartZoomController, TimeZoomViewBox, zoomedBackground

receiveColour = QColor("#14B8A6")  # teal, close to the app icon's pulse
sendColour = QColor("#F48120")  # orange, as on the Dropouts chart for Cloudflare
fillAlpha = 70
receiveLabel = "Receiving (Kbps)"
bandColour = QColor(255, 70, 70, 70)  # the same light red as the Dropouts chart
sendLabel = "Sending (Kbps)"
minimumTopKbps = 10.0


class _Series:
    """Recent points of one chart and the curve that draws them."""

    def __init__(self, curve: pg.PlotDataItem) -> None:
        self.curve = curve
        self.times: deque[float] = deque()
        self.values: deque[float] = deque()

    def add(self, timestamp: float, value: float) -> None:
        self.times.append(timestamp)
        self.values.append(value)

    def trimBefore(self, cutoff: float) -> None:
        while self.times and self.times[0] < cutoff:
            self.times.popleft()
            self.values.popleft()

    def redraw(self) -> None:
        self.curve.setData(
            np.fromiter(self.times, dtype=float, count=len(self.times)),
            np.fromiter(self.values, dtype=float, count=len(self.values)),
        )

    def highestSince(self, since: float) -> float:
        recent = (v for t, v in zip(self.times, self.values, strict=True) if t >= since)
        return max(recent, default=0.0)

    def highestBetween(self, left: float, right: float) -> float:
        visible = (v for t, v in zip(self.times, self.values, strict=True) if left <= t <= right)
        return max(visible, default=0.0)


@dataclass(slots=True)
class _Band:
    """One dropout, drawn on both charts."""

    receiveRegion: pg.LinearRegionItem
    sendRegion: pg.LinearRegionItem
    end: float | None  # None while the dropout is still going on

    @property
    def regions(self) -> tuple[pg.LinearRegionItem, pg.LinearRegionItem]:
        return (self.receiveRegion, self.sendRegion)


class TrafficChartsWidget(QWidget):
    """Receiving chart above the sending chart."""

    def __init__(
        self,
        windowSeconds: float = appConfig.activityChartWindowSeconds,
        keepSeconds: float = appConfig.activityChartKeepSeconds,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.windowSeconds = windowSeconds
        self.keepSeconds = max(keepSeconds, windowSeconds)
        self._latest = 0.0
        self._bands: dict[float, _Band] = {}
        self._activeBandStart: float | None = None

        self.graphics = pg.GraphicsLayoutWidget()
        self.graphics.setObjectName("trafficCharts")
        self.receivePlot = self._makePlot(0, receiveLabel)
        self.sendPlot = self._makePlot(1, sendLabel)
        self.sendPlot.setXLink(self.receivePlot)
        self.zoom = ChartZoomController(
            [self.receivePlot, self.sendPlot],
            [self.graphics],
            self._applyLiveView,
            self._fitVisibleY,
            lambda: self.keepSeconds,
            self,
        )
        self.zoom.zoomStateChanged.connect(self._onZoomStateChanged)

        self.receiveSeries = _Series(self._makeCurve(self.receivePlot, receiveColour))
        self.sendSeries = _Series(self._makeCurve(self.sendPlot, sendColour))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.graphics)
        self.applyColors()

    @property
    def zoomBar(self):
        """The zoom controls. The tab puts them on the right of its top button row."""
        return self.zoom.bar

    def _makePlot(self, row: int, label: str) -> pg.PlotItem:
        plot = pg.PlotItem(
            viewBox=TimeZoomViewBox(), axisItems={"bottom": pg.DateAxisItem(orientation="bottom")}
        )
        self.graphics.addItem(plot, row=row, col=0)
        plot.setLabel("left", label)
        plot.showGrid(x=True, y=True, alpha=0.25)
        plot.setYRange(0, minimumTopKbps, padding=0)
        return plot

    def _makeCurve(self, plot: pg.PlotItem, colour: QColor) -> pg.PlotDataItem:
        fill = QColor(colour)
        fill.setAlpha(fillAlpha)
        return plot.plot([], [], pen=pg.mkPen(colour, width=2), fillLevel=0, brush=pg.mkBrush(fill))

    # ---- what the tab tells the charts ----

    def addSample(self, sample: TrafficSample) -> None:
        timestamp = sample.timestamp.timestamp()
        self._latest = max(self._latest, timestamp)
        self.receiveSeries.add(timestamp, max(0.0, sample.receiveKbps))
        self.sendSeries.add(timestamp, max(0.0, sample.sendKbps))
        self._refresh()


    def setWindowMinutes(self, minutes: float) -> None:
        """Show this many minutes. Older points and bands outside the kept time go away."""
        self.windowSeconds = max(1.0, float(minutes) * 60.0)
        self.keepSeconds = self.windowSeconds * 2
        self.zoom.leaveZoomIfAsked()  # a new time window is shown in full, live again
        self._refresh()

    def clear(self) -> None:
        """Remove the traffic lines. A dropout that is still going on keeps its bands."""
        for series in (self.receiveSeries, self.sendSeries):
            series.times.clear()
            series.values.clear()
            series.redraw()
        for key in [k for k, band in self._bands.items() if band.end is not None]:
            self._removeBand(key)
        self._latest = 0.0
        self.zoom.leaveZoomIfAsked()

    # ---- dropouts (the same light-red bands as the Dropouts chart) ----

    def startDropout(self, start: datetime) -> None:
        """Show a band from start on both charts; it grows until endDropout."""
        key = start.timestamp()
        if key in self._bands:
            return
        regions = []
        for plot in (self.receivePlot, self.sendPlot):
            region = pg.LinearRegionItem(
                values=(key, max(key, self._latest)),
                movable=False,
                brush=bandColour,
                pen=pg.mkPen(None),
            )
            region.setZValue(-10)
            plot.addItem(region, ignoreBounds=True)
            regions.append(region)
        self._bands[key] = _Band(regions[0], regions[1], None)
        self._activeBandStart = key

    def endDropout(self, start: datetime, end: datetime) -> None:
        """Make both bands final: they now end where the internet came back."""
        key = start.timestamp()
        if key not in self._bands:
            self.startDropout(start)
        band = self._bands[key]
        band.end = end.timestamp()
        for region in band.regions:
            region.setRegion((key, band.end))
        if self._activeBandStart == key:
            self._activeBandStart = None
        if self._latest > 0:
            self._updateBands(self._latest - self.keepSeconds)

    def _removeBand(self, key: float) -> None:
        band = self._bands.pop(key)
        self.receivePlot.removeItem(band.receiveRegion)
        self.sendPlot.removeItem(band.sendRegion)

    def _updateBands(self, cutoff: float) -> None:
        for key in [
            k for k, band in self._bands.items() if band.end is not None and band.end < cutoff
        ]:
            self._removeBand(key)
        if self._activeBandStart in self._bands:
            band = self._bands[self._activeBandStart]
            right = max(self._activeBandStart, self._latest)
            for region in band.regions:
                region.setRegion((self._activeBandStart, right))

    def bandCount(self) -> int:
        return len(self._bands)

    def activeBandCount(self) -> int:
        return sum(1 for band in self._bands.values() if band.end is None)

    def bandSpans(self) -> list[tuple[float, float | None]]:
        return [(start, band.end) for start, band in self._bands.items()]

    def bandRegions(self, start: datetime) -> tuple[pg.LinearRegionItem, pg.LinearRegionItem]:
        """The band on the Receiving chart and the one on the Sending chart."""
        return self._bands[start.timestamp()].regions

    # ---- facts about what is drawn (also used by the tests) ----

    def receiveValues(self) -> list[float]:
        return list(self.receiveSeries.values)

    def sendValues(self) -> list[float]:
        return list(self.sendSeries.values)

    def pointCount(self) -> int:
        return len(self.receiveSeries.times)

    # ---- drawing ----

    def applyColors(self) -> None:
        """Use the window's own colours, so light and dark themes both look right."""
        palette = self.palette()
        background = palette.color(QPalette.ColorRole.Base)
        text = palette.color(QPalette.ColorRole.Text)
        # While zoomed, keep the warm zoomed tint, also after a theme change.
        if self.zoom.isZoomed:
            background = zoomedBackground(background)
        self.graphics.setBackground(background)
        for plot in (self.receivePlot, self.sendPlot):
            for axisName in ("left", "bottom"):
                axis = plot.getAxis(axisName)
                axis.setPen(pg.mkPen(text))
                axis.setTextPen(pg.mkPen(text))

    def _onZoomStateChanged(self, _zoomed: bool) -> None:
        """Change the chart background as soon as the chart is zoomed or live again."""
        self.applyColors()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self.applyColors()
        super().changeEvent(event)

    def _refresh(self) -> None:
        cutoff = self._latest - self.keepSeconds
        for series in (self.receiveSeries, self.sendSeries):
            series.trimBefore(cutoff)
            series.redraw()
        self._updateBands(cutoff)
        if self.zoom.isZoomed:  # while zoomed, the time view stays where the user put it
            self.zoom.refreshVisibleY()
        else:
            self._applyLiveView()

    def _applyLiveView(self) -> None:
        """Show the full rolling time window, with both Y axes fitted to it."""
        since = self._latest - self.windowSeconds
        self.zoom.beginProgrammaticUpdate()
        try:
            for series, plot in (
                (self.receiveSeries, self.receivePlot),
                (self.sendSeries, self.sendPlot),
            ):
                top = max(minimumTopKbps, series.highestSince(since) * 1.15)
                plot.setYRange(0, top, padding=0)
            if self._latest > 0:
                self.receivePlot.setXRange(since, self._latest, padding=0)
        finally:
            self.zoom.endProgrammaticUpdate()

    def _fitVisibleY(self) -> None:
        """While zoomed, fit each Y axis to its curve inside the visible time."""
        for series, plot in (
            (self.receiveSeries, self.receivePlot),
            (self.sendSeries, self.sendPlot),
        ):
            left, right = plot.viewRange()[0]
            top = max(minimumTopKbps, series.highestBetween(left, right) * 1.15)
            plot.setYRange(0, top, padding=0)
