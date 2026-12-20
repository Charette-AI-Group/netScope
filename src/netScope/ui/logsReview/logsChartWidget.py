"""Review chart for saved daily ping logs: curves for each target plus dropout bands.

Reuses the same TimeZoomViewBox, ChartZoomController and zoomed background tint as
the live charts, with Reset Zoom showing the full time span of the loaded log file(s).
"""

from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QVBoxLayout, QWidget

from netScope import appConfig
from netScope.models.logReviewData import LogReviewData
from netScope.ui.widgets.chartZoomBar import (
    ChartZoomBar,
    ChartZoomController,
    TimeZoomViewBox,
    zoomedBackground,
)

targetColours = {"Router": "#2e9e44", "Cloudflare": "#f48120", "Google": "#3b7ddd"}
otherColour = "#8a8a8a"
bandColour = QColor(255, 70, 70, 70)
yAxisLabel = "Ping (ms)"
xAxisLabel = "Time"
defaultTargets = tuple(name for name, _ in appConfig.defaultProbeTargets)


class LogsChartWidget(QWidget):
    """Static-data ping chart with interactive time-axis zoom, pan and Reset Zoom."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data = LogReviewData()
        self._curves: dict[str, pg.PlotDataItem] = {}
        self._cachedArrays: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._bandRegions: list[pg.LinearRegionItem] = []

        plotItem = pg.PlotItem(
            viewBox=TimeZoomViewBox(), axisItems={"bottom": pg.DateAxisItem(orientation="bottom")}
        )
        self.plotWidget = pg.PlotWidget(plotItem=plotItem)
        self.plotWidget.setObjectName("logsPlotWidget")
        self.plotItem = self.plotWidget.getPlotItem()
        self.plotItem.setLabel("left", yAxisLabel)
        self.plotItem.setLabel("bottom", xAxisLabel)
        self.plotItem.showGrid(x=True, y=True, alpha=0.25)
        self.zoom = ChartZoomController(
            [self.plotItem],
            [self.plotWidget],
            self._applyFullView,
            self._fitVisibleY,
            self._fullSpanSeconds,
            self,
        )
        self.zoom.zoomStateChanged.connect(self._onZoomStateChanged)
        self.plotItem.setYRange(0, appConfig.liveChartMinTopMs, padding=0)
        self.legend = self.plotItem.addLegend(offset=(10, 10))

        for name in defaultTargets:
            self._ensureCurve(name)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plotWidget)
        self.applyColors()

    @property
    def zoomBar(self) -> ChartZoomBar:
        """The zoom controls. The tab puts them on the right of its top button row."""
        return self.zoom.bar

    # ---- data ----

    def setData(self, data: LogReviewData) -> None:
        """Replace the curves and dropout bands with a newly loaded LogReviewData."""
        self._data = data
        self._cachedArrays.clear()

        for region in self._bandRegions:
            self.plotItem.removeItem(region)
        self._bandRegions.clear()

        for name, curve in self._curves.items():
            if name not in data.series:
                curve.setData([], [])

        for name, series in data.series.items():
            curve = self._ensureCurve(name)
            xs = np.asarray(series.timestamps, dtype=float)
            ys = np.asarray(series.valuesMs, dtype=float)
            self._cachedArrays[name] = (xs, ys)
            curve.setData(xs, ys)

        for band in data.dropoutBands:
            region = pg.LinearRegionItem(
                values=(band.startTs, band.endTs),
                movable=False,
                brush=bandColour,
                pen=pg.mkPen(None),
            )
            region.setZValue(-10)
            self.plotItem.addItem(region, ignoreBounds=True)
            self._bandRegions.append(region)

        self.zoom.leaveZoomIfAsked()
        self._applyFullView()

    def clear(self) -> None:
        """Clear all curves and bands and leave zoomed mode."""
        self.setData(LogReviewData())

    # ---- facts about what is drawn (also used by tests) ----

    def seriesNames(self) -> list[str]:
        return list(self._curves)

    def pointCount(self, name: str) -> int:
        pair = self._cachedArrays.get(name)
        return 0 if pair is None else int(pair[0].size)

    def bandCount(self) -> int:
        return len(self._bandRegions)

    # ---- drawing & themes ----

    def applyColors(self) -> None:
        """Use the window's own colours, keeping the zoomed tint when zoomed."""
        palette = self.palette()
        background = palette.color(QPalette.ColorRole.Base)
        text = palette.color(QPalette.ColorRole.Text)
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
        self.applyColors()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self.applyColors()
        super().changeEvent(event)

    def _ensureCurve(self, name: str) -> pg.PlotDataItem:
        if name in self._curves:
            return self._curves[name]
        colour = targetColours.get(name, otherColour)
        curve = self.plotItem.plot(
            [],
            [],
            name=name,
            pen=pg.mkPen(colour, width=2),
            connect="finite",
        )
        curve.setDownsampling(auto=True, method="peak")
        curve.setClipToView(True)
        self._curves[name] = curve
        return curve

    def _fullSpanSeconds(self) -> float:
        if self._data.startTs is not None and self._data.endTs is not None:
            span = max(1.0, self._data.endTs - self._data.startTs)
            return span * 1.03
        return float(appConfig.liveChartWindowSeconds)

    def _applyFullView(self) -> None:
        """Show the full time span of the loaded log file(s), with Y fitted to it."""
        self.zoom.beginProgrammaticUpdate()
        try:
            if self._data.startTs is None or self._data.endTs is None:
                self.plotItem.setYRange(0, appConfig.liveChartMinTopMs, padding=0)
                return
            span = max(1.0, self._data.endTs - self._data.startTs)
            pad = span * 0.015
            self.plotItem.setXRange(self._data.startTs - pad, self._data.endTs + pad, padding=0)
            self._fitVisibleY()
        finally:
            self.zoom.endProgrammaticUpdate()

    def _fitVisibleY(self) -> None:
        """Fit the Y axis from 0 to the highest visible ping + 15%."""
        left, right = self.plotItem.viewRange()[0]
        highest = 0.0
        for xs, ys in self._cachedArrays.values():
            if xs.size == 0:
                continue
            i0 = int(np.searchsorted(xs, left, side="left"))
            i1 = int(np.searchsorted(xs, right, side="right"))
            if i1 <= i0:
                continue
            visible = ys[i0:i1]
            finite = visible[np.isfinite(visible)]
            if finite.size > 0:
                highest = max(highest, float(np.max(finite)))
        top = max(float(appConfig.liveChartMinTopMs), math.ceil(highest * 1.15))
        self.plotItem.setYRange(0, top, padding=0)
