"""Zoom and pan controls shared by the live charts, focused on the time (X) axis.

A small bar on the top button row, from left to right: Reset Zoom, Zoom In, Zoom Out
and Pan. While the chart is zoomed, Reset Zoom is green and the chart background
changes colour. Zoom In is driven by a mouse selection on the chart: the
user drags across a time span and the chart zooms into that time. The Y axis is not
moved by the mouse; it always fits the curves in the visible time.

While the user looks at a part of the chart, new data keeps being drawn but the time
view stays where the user put it. Reset Zoom goes back to the live rolling window.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import pyqtgraph as pg
from PySide6 import QtGui
from PySide6.QtCore import QEvent, QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QPushButton,
    QWidget,
)

zoomOutStep = 1.5  # Zoom Out makes the visible time span 1.5 times wider

panTip = "Drag with the left mouse button to move along the time axis. Use the mouse wheel to zoom."
zoomInTip = "Drag across a time span on the chart to zoom into that time."
zoomOutTip = "Show 1.5 times more time around the middle of the view."
resetTip = "Show the full live time window again. You can also double-click the chart."
resetZoomedStyle = (
    "QPushButton { background-color: #2e9e44; color: white; font-weight: bold;"
    " border: 1px solid #248036; border-radius: 3px; padding: 2px 10px; }"
    "QPushButton:disabled { background-color: #8fbf9a; }"
)

# The active tool (Zoom In or Pan) is blue with white text, clear in light and dark themes.
checkedToolStyle = (
    "QPushButton:checked { background-color: #3b7ddd; color: white; font-weight: bold;"
    " border: 1px solid #2f66b8; border-radius: 3px; padding: 2px 10px; }"
)

buttonHorizontalPadding = 24

# Background of a zoomed chart: warm tints that stay clear of the light-red dropout bands.
zoomedLightBackground = "#e4f5e8"
zoomedDarkBackground = "#193022"


def zoomedBackground(normalBackground: QColor) -> QColor:
    """The zoomed tint that matches a normal background: dark tint if it is dark."""
    if normalBackground.lightness() < 128:
        return QColor(zoomedDarkBackground)
    return QColor(zoomedLightBackground)


class TimeZoomViewBox(pg.ViewBox):
    """A ViewBox whose Zoom In selection only picks a time span.

    The selection band covers the full height of the chart, and releasing the mouse
    zooms the time (X) axis only. The Y axis is left to the chart.
    """

    def updateScaleBox(self, p1, p2) -> None:
        band = QRectF(p1, p2)
        band = self.childGroup.mapRectFromParent(band).normalized()
        view = self.viewRect()
        band.setTop(view.top())
        band.setHeight(view.height())
        self.rbScaleBox.setPos(band.topLeft())
        self.rbScaleBox.setTransform(QtGui.QTransform.fromScale(band.width(), band.height()))
        self.rbScaleBox.show()

    def showAxRect(self, ax, **kwargs) -> None:
        """Zoom into the selected time span, without changing the Y axis."""
        ax = ax.normalized()
        if ax.width() <= 0:
            return
        self.setXRange(ax.left(), ax.right(), padding=0)
        self.sigRangeChangedManually.emit(self.state["mouseEnabled"])


class ChartZoomBar(QWidget):
    """Reset Zoom, Zoom In, Zoom Out and Pan, in that order from the left."""

    panRequested = Signal()
    zoomInRequested = Signal()
    zoomOutRequested = Signal()
    resetRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chartZoomBar")
        self.resetZoomButton = self._makeButton("Reset Zoom", resetTip)
        self.panButton = self._makeButton("Pan", panTip, checkable=True)
        self.zoomInButton = self._makeButton("Zoom In", zoomInTip, checkable=True)
        self.zoomOutButton = self._makeButton("Zoom Out", zoomOutTip)

        self.zoomInButton.setChecked(True)  # dragging on a chart selects a time to zoom into
        for button in (self.zoomInButton, self.panButton):
            button.setStyleSheet(checkedToolStyle)
        self.modeGroup = QButtonGroup(self)
        self.modeGroup.setExclusive(True)
        self.modeGroup.addButton(self.panButton)
        self.modeGroup.addButton(self.zoomInButton)

        self.panButton.clicked.connect(self.panRequested)
        self.zoomInButton.clicked.connect(self.zoomInRequested)
        self.zoomOutButton.clicked.connect(self.zoomOutRequested)
        self.resetZoomButton.clicked.connect(self.resetRequested)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        for widget in (
            self.resetZoomButton,
            self.zoomInButton,
            self.zoomOutButton,
            self.panButton,
        ):
            layout.addWidget(widget)
        self.setZoomed(False)

    def widgetsInOrder(self) -> list[QWidget]:
        """The widgets from left to right, without the stretch (used by the tests)."""
        layout = self.layout()
        found = [layout.itemAt(i).widget() for i in range(layout.count())]
        return [widget for widget in found if widget is not None]

    def _makeButton(self, text: str, tip: str, checkable: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(text[0].lower() + text[1:].replace(" ", "") + "Button")
        button.setToolTip(tip)
        button.setCheckable(checkable)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setFixedHeight(24)
        boldFont = QtGui.QFont(button.font())
        boldFont.setBold(True)
        textWidth = QtGui.QFontMetrics(boldFont).horizontalAdvance(text)
        button.setFixedWidth(textWidth + buttonHorizontalPadding)
        return button

    def setZoomed(self, zoomed: bool) -> None:
        """Make Reset Zoom green while the chart is zoomed, like the running Logging button."""
        self.resetZoomButton.setStyleSheet(resetZoomedStyle if zoomed else "")


class ChartZoomController(QObject):
    """Connects one zoom bar to one or more plots that share the same time axis."""

    # True when the chart becomes zoomed, False when it is live again.
    zoomStateChanged = Signal(bool)

    def __init__(
        self,
        plots: Sequence[pg.PlotItem],
        views: Sequence[QWidget],
        applyLiveView: Callable[[], None],
        fitVisibleY: Callable[[], None],
        maxSpanSeconds: Callable[[], float],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.plots = list(plots)
        self.applyLiveView = applyLiveView
        self.fitVisibleY = fitVisibleY
        self.maxSpanSeconds = maxSpanSeconds
        self.bar = ChartZoomBar()
        self._isZoomed = False
        self._updatingRange = False

        for plot in self.plots:
            plot.setMouseEnabled(x=True, y=False)  # zoom and pan only move the time axis
            plot.setMenuEnabled(False)
            plot.hideButtons()
            viewBox = plot.getViewBox()
            viewBox.setMouseMode(pg.ViewBox.RectMode)  # Zoom In is the default tool
            viewBox.sigRangeChangedManually.connect(self._onManualRangeChange)
        self._views = list(views)
        for view in self._views:
            view.viewport().installEventFilter(self)

        self.bar.panRequested.connect(lambda: self.setMouseMode(pg.ViewBox.PanMode))
        self.bar.zoomInRequested.connect(lambda: self.setMouseMode(pg.ViewBox.RectMode))
        self.bar.zoomOutRequested.connect(self.zoomOut)
        self.bar.resetRequested.connect(self.resetZoom)

    # ---- state ----

    @property
    def isZoomed(self) -> bool:
        """True while the user holds the time view; live data then does not move it."""
        return self._isZoomed

    def beginProgrammaticUpdate(self) -> None:
        self._updatingRange = True

    def endProgrammaticUpdate(self) -> None:
        self._updatingRange = False

    def _setZoomed(self, zoomed: bool) -> None:
        if zoomed != self._isZoomed:
            self._isZoomed = zoomed
            self.bar.setZoomed(zoomed)
            self.zoomStateChanged.emit(zoomed)

    def _onManualRangeChange(self, _mask: object = None) -> None:
        if self._updatingRange:
            return
        self._setZoomed(True)
        self._fitY()

    def _fitY(self) -> None:
        self._updatingRange = True
        try:
            self.fitVisibleY()
        finally:
            self._updatingRange = False

    def refreshVisibleY(self) -> None:
        """Called when new data arrives while zoomed, so Y follows the visible curves."""
        if self._isZoomed:
            self._fitY()

    # ---- actions ----

    def setMouseMode(self, mode: int) -> None:
        for plot in self.plots:
            plot.getViewBox().setMouseMode(mode)
        self.bar.panButton.setChecked(mode == pg.ViewBox.PanMode)
        self.bar.zoomInButton.setChecked(mode == pg.ViewBox.RectMode)

    def mouseMode(self) -> int:
        return self.plots[0].getViewBox().state["mouseMode"]

    def zoomOut(self) -> None:
        """Show 1.5 times more time around the middle, up to the kept history."""
        viewBox = self.plots[0].getViewBox()
        xLow, xHigh = viewBox.viewRange()[0]
        span = xHigh - xLow
        limit = max(self.maxSpanSeconds(), span)
        newSpan = min(span * zoomOutStep, limit)
        middle = (xLow + xHigh) / 2
        self._setZoomed(True)
        self._updatingRange = True
        try:
            viewBox.setXRange(middle - newSpan / 2, middle + newSpan / 2, padding=0)
        finally:
            self._updatingRange = False
        self._fitY()

    def resetZoom(self) -> None:
        """Back to the full live time window, following new data again."""
        self._setZoomed(False)
        self.applyLiveView()

    def leaveZoomIfAsked(self) -> None:
        """Used when the time window changes or the chart is cleared."""
        self._setZoomed(False)

    # ---- double-click on a chart resets the zoom ----

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.MouseButtonDblClick
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.resetZoom()
            return True
        return super().eventFilter(watched, event)

