"""Live ping chart: one line per target, red bands where the internet was down.

Draws only; it never pings or writes files. Failed pings are stored as NaN, so
the line breaks there instead of joining across the outage.
"""

from __future__ import annotations

import math
import time
import warnings
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QVBoxLayout, QWidget

from netScope import appConfig
from netScope.models.probeResult import ProbeResult
from netScope.ui.widgets.chartZoomBar import ChartZoomController, TimeZoomViewBox, zoomedBackground

nan = float("nan")

# pyqtgraph measures the symbols of a line that is all NaN (every ping failed) and numpy
# complains. The chart is right to show nothing there, so this one warning is not wanted.
warnings.filterwarnings("ignore", message="All-NaN slice encountered", category=RuntimeWarning)

# Colours that read well on both a light and a dark background.
targetColours = {"Router": "#2e9e44", "Cloudflare": "#f48120", "Google": "#3b7ddd"}
otherColour = "#8a8a8a"
bandColour = QColor(255, 70, 70, 70)
yAxisLabel = "Ping (ms)"
xAxisLabel = "Time"


class _Series:
    """The recent points of one target and the line that draws them."""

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
        found = [v for t, v in zip(self.times, self.values, strict=True) if t >= since and v == v]
        return max(found, default=0.0)


@dataclass(slots=True)
class _Band:
    region: pg.LinearRegionItem
    end: float | None  # None while the dropout is still going on


class LiveChartWidget(QWidget):
    """Scrolling chart of the last few minutes."""

    def __init__(
        self,
        targetNames: Sequence[str] | None = None,
        windowSeconds: float = appConfig.liveChartWindowSeconds,
        keepSeconds: float = appConfig.liveChartKeepSeconds,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.windowSeconds = windowSeconds
        self.keepSeconds = max(keepSeconds, windowSeconds)
        self._latest = 0.0
        self._series: dict[str, _Series] = {}
        self._bands: dict[float, _Band] = {}
        self._activeBandStart: float | None = None

        plotItem = pg.PlotItem(
            viewBox=TimeZoomViewBox(), axisItems={"bottom": pg.DateAxisItem(orientation="bottom")}
        )
        self.plotWidget = pg.PlotWidget(plotItem=plotItem)
        self.plotWidget.setObjectName("plotWidget")
        self.plotItem = self.plotWidget.getPlotItem()
        self.plotItem.setLabel("left", yAxisLabel)
        self.plotItem.setLabel("bottom", xAxisLabel)
        self.plotItem.showGrid(x=True, y=True, alpha=0.25)
        self.zoom = ChartZoomController(
            [self.plotItem],
            [self.plotWidget],
            self._applyLiveView,
            self._fitVisibleY,
            lambda: self.keepSeconds,
            self,
        )
        self.zoom.zoomStateChanged.connect(self._onZoomStateChanged)
        self.plotItem.setYRange(0, appConfig.liveChartMinTopMs, padding=0)
        self.legend = self.plotItem.addLegend(offset=(10, 10))

        names = (
            targetNames
            if targetNames is not None
            else [n for n, _ in appConfig.defaultProbeTargets]
        )
        for name in names:
            self._addSeries(name)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plotWidget)
        self.applyColors()

    @property
    def zoomBar(self):
        """The zoom controls. The tab puts them on the right of its top button row."""
        return self.zoom.bar

    # ---- what the window can tell the chart ----

    def addRound(self, results: Sequence[ProbeResult]) -> None:
        """Add one round. A failed ping becomes NaN, a gap in the line."""
        if not results:
            return
        for result in results:
            timestamp = result.timestamp.timestamp()
            self._latest = max(self._latest, timestamp)
            ok = result.success and result.roundTripMs is not None
            self._seriesFor(result.targetName).add(timestamp, result.roundTripMs if ok else nan)
        self._refresh()

    def addBreak(self) -> None:
        """Start a new stretch of data (logging was stopped and started again)."""
        if not any(series.times for series in self._series.values()):
            return  # nothing drawn yet, so nothing to separate
        now = time.time()
        for series in self._series.values():
            series.add(now, nan)
        self._latest = max(self._latest, now)
        self._refresh()

    def startDropout(self, start: datetime) -> None:
        """Show a red band from start; it grows with every round until endDropout."""
        key = start.timestamp()
        if key in self._bands:
            return
        region = pg.LinearRegionItem(
            values=(key, max(key, self._latest)),
            movable=False,
            brush=bandColour,
            pen=pg.mkPen(None),
        )
        region.setZValue(-10)
        self.plotItem.addItem(region, ignoreBounds=True)
        self._bands[key] = _Band(region, None)
        self._activeBandStart = key

    def endDropout(self, start: datetime, end: datetime) -> None:
        """Make the band final: it now ends where the internet came back."""
        key = start.timestamp()
        if key not in self._bands:
            self.startDropout(start)
        band = self._bands[key]
        band.end = end.timestamp()
        band.region.setRegion((key, band.end))
        self._latest = max(self._latest, band.end)
        if self._activeBandStart == key:
            self._activeBandStart = None
        self._refresh()


    def setWindowMinutes(self, minutes: float) -> None:
        """Show this many minutes. Older points and bands outside the kept time go away."""
        self.windowSeconds = max(1.0, float(minutes) * 60.0)
        self.keepSeconds = self.windowSeconds * 2
        self.zoom.leaveZoomIfAsked()  # a new time window is shown in full, live again
        self._refresh()

    def clear(self) -> None:
        for series in self._series.values():
            series.times.clear()
            series.values.clear()
            series.redraw()
        for band in self._bands.values():
            self.plotItem.removeItem(band.region)
        self._bands.clear()
        self._activeBandStart = None
        self._latest = 0.0
        self.zoom.leaveZoomIfAsked()

    # ---- facts about what is drawn (also used by the tests) ----

    def seriesNames(self) -> list[str]:
        return list(self._series)

    def seriesValues(self, name: str) -> list[float]:
        return list(self._series[name].values)

    def pointCount(self, name: str) -> int:
        return len(self._series[name].times)

    def bandCount(self) -> int:
        return len(self._bands)

    def activeBandCount(self) -> int:
        return sum(1 for band in self._bands.values() if band.end is None)

    def bandSpans(self) -> list[tuple[float, float | None]]:
        return [(start, band.end) for start, band in self._bands.items()]

    # ---- drawing ----

    def applyColors(self) -> None:
        """Use the window's own colours, so light and dark themes both look right."""
        palette = self.palette()
        background = palette.color(QPalette.ColorRole.Base)
        text = palette.color(QPalette.ColorRole.Text)
        # While zoomed, keep the warm zoomed tint, also after a theme change.
        if self.zoom.isZoomed:
            background = zoomedBackground(background)
        self.plotWidget.setBackground(background)
        for axisName in ("left", "bottom"):
            axis = self.plotItem.getAxis(axisName)
            axis.setPen(pg.mkPen(text))
            axis.setTextPen(pg.mkPen(text))
        self.legend.setLabelTextColor(text)
        self.legend.setBrush(
            pg.mkBrush(QColor(background.red(), background.green(), background.blue(), 200))
        )
        self.legend.setPen(pg.mkPen(QColor(text.red(), text.green(), text.blue(), 80)))

    def _onZoomStateChanged(self, _zoomed: bool) -> None:
        """Change the chart background as soon as the chart is zoomed or live again."""
        self.applyColors()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self.applyColors()
        super().changeEvent(event)

    def _addSeries(self, name: str) -> _Series:
        colour = targetColours.get(name, otherColour)
        curve = self.plotItem.plot(
            [],
            [],
            name=name,
            pen=pg.mkPen(colour, width=2),
            connect="finite",
            symbol="o",
            symbolSize=4,
            symbolPen=None,
            symbolBrush=pg.mkBrush(colour),
        )
        series = _Series(curve)
        self._series[name] = series
        return series

    def _seriesFor(self, name: str) -> _Series:
        return self._series.get(name) or self._addSeries(name)

    def _refresh(self) -> None:
        cutoff = self._latest - self.keepSeconds
        for series in self._series.values():
            series.trimBefore(cutoff)
            series.redraw()
        self._updateBands(cutoff)
        self._updateRanges()
        self.zoom.refreshVisibleY()

    def _updateBands(self, cutoff: float) -> None:
        for key in [
            k for k, band in self._bands.items() if band.end is not None and band.end < cutoff
        ]:
            self.plotItem.removeItem(self._bands.pop(key).region)
        if self._activeBandStart in self._bands:
            band = self._bands[self._activeBandStart]
            band.region.setRegion((self._activeBandStart, max(self._activeBandStart, self._latest)))

    def _updateRanges(self) -> None:
        if self._latest <= 0 or self.zoom.isZoomed:
            return  # while the user looks at a part of the chart, the view stays put
        self._applyLiveView()

    def _applyLiveView(self) -> None:
        """Show the full rolling time window, with the Y axis fitted to it."""
        self.zoom.beginProgrammaticUpdate()
        try:
            if self._latest <= 0:
                self.plotItem.setYRange(0, appConfig.liveChartMinTopMs, padding=0)
                return
            self._setLiveRanges()
        finally:
            self.zoom.endProgrammaticUpdate()

    def _setLiveRanges(self) -> None:
        since = self._latest - self.windowSeconds
        highest = max((s.highestSince(since) for s in self._series.values()), default=0.0)
        top = max(float(appConfig.liveChartMinTopMs), math.ceil(highest * 1.15))
        self.plotItem.setXRange(since, self._latest, padding=0)
        self.plotItem.setYRange(0, top, padding=0)

    def _fitVisibleY(self) -> None:
        """While zoomed, fit the Y axis to the curves inside the visible time."""
        left, right = self.plotItem.viewRange()[0]
        highest = 0.0
        for series in self._series.values():
            for stamp, value in zip(series.times, series.values, strict=True):
                if left <= stamp <= right and value == value:
                    highest = max(highest, value)
        top = max(float(appConfig.liveChartMinTopMs), math.ceil(highest * 1.15))
        self.plotItem.setYRange(0, top, padding=0)
