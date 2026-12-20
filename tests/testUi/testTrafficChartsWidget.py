"""Tests for the two traffic charts."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from netScope.models.trafficSample import TrafficSample
from netScope.ui.activity.trafficChartsWidget import TrafficChartsWidget


def makeSample(receive: float, send: float, second: int = 0) -> TrafficSample:
    return TrafficSample(
        datetime(2026, 12, 18, 7, 0, second), "Wi-Fi", receive, send, 0, 0, receive, send
    )


def testSamplesFillBothCharts(qtbot) -> None:
    charts = TrafficChartsWidget()
    qtbot.addWidget(charts)
    charts.addSample(makeSample(100.0, 20.0))
    charts.addSample(makeSample(50.0, 5.0))
    assert charts.receiveValues() == [100.0, 50.0]
    assert charts.sendValues() == [20.0, 5.0]
    assert charts.pointCount() == 2


def testClearEmptiesBothCharts(qtbot) -> None:
    charts = TrafficChartsWidget()
    qtbot.addWidget(charts)
    charts.addSample(makeSample(1.0, 1.0))
    charts.clear()
    assert charts.pointCount() == 0 and charts.sendValues() == []


def testOldPointsAreForgotten(qtbot) -> None:
    charts = TrafficChartsWidget(windowSeconds=5, keepSeconds=10)
    qtbot.addWidget(charts)
    for second in range(50):
        charts.addSample(makeSample(1.0, 1.0, second))
    assert charts.pointCount() <= 11


def testNegativeValuesAreNotDrawn(qtbot) -> None:
    charts = TrafficChartsWidget()
    qtbot.addWidget(charts)
    charts.addSample(makeSample(-5.0, -1.0))
    assert charts.receiveValues() == [0.0]


def at(second: int) -> datetime:
    return datetime(2026, 12, 18, 7, 0, 0) + timedelta(seconds=second)


def itemsOf(plot) -> list:
    return list(plot.items)


def testADropoutStartAddsABandOnBothCharts(qtbot) -> None:
    charts = TrafficChartsWidget()
    qtbot.addWidget(charts)
    charts.addSample(makeSample(1.0, 1.0, 0))
    charts.startDropout(at(0))
    assert charts.bandCount() == 1 and charts.activeBandCount() == 1
    receive, send = charts.bandRegions(at(0))
    assert receive in itemsOf(charts.receivePlot)
    assert send in itemsOf(charts.sendPlot)
    for region in (receive, send):
        assert not region.movable
        assert region.brush.color().getRgb() == (255, 70, 70, 70)


def testAnActiveBandGrowsWithNewSamplesOnBothCharts(qtbot) -> None:
    charts = TrafficChartsWidget()
    qtbot.addWidget(charts)
    charts.addSample(makeSample(1.0, 1.0, 0))
    charts.startDropout(at(1))
    charts.addSample(makeSample(1.0, 1.0, 5))
    for region in charts.bandRegions(at(1)):
        left, right = region.getRegion()
        assert left == at(1).timestamp()
        assert right == at(5).timestamp()


def testADropoutEndFixesBothBands(qtbot) -> None:
    charts = TrafficChartsWidget()
    qtbot.addWidget(charts)
    charts.addSample(makeSample(1.0, 1.0, 0))
    charts.startDropout(at(1))
    charts.addSample(makeSample(1.0, 1.0, 5))
    charts.endDropout(at(1), at(4))
    assert charts.activeBandCount() == 0
    charts.addSample(makeSample(1.0, 1.0, 9))
    for region in charts.bandRegions(at(1)):
        assert tuple(region.getRegion()) == (at(1).timestamp(), at(4).timestamp())


def testOldFinishedBandsAreForgotten(qtbot) -> None:
    charts = TrafficChartsWidget(windowSeconds=5, keepSeconds=10)
    qtbot.addWidget(charts)
    charts.addSample(makeSample(1.0, 1.0, 0))
    charts.startDropout(at(0))
    charts.endDropout(at(0), at(2))
    charts.startDropout(at(3))  # still going on
    for second in range(3, 40):
        charts.addSample(makeSample(1.0, 1.0, second))
    assert charts.bandCount() == 1 and charts.activeBandCount() == 1


def testClearKeepsTheBandOfADropoutStillGoingOn(qtbot) -> None:
    charts = TrafficChartsWidget()
    qtbot.addWidget(charts)
    charts.addSample(makeSample(1.0, 1.0, 0))
    charts.startDropout(at(0))
    charts.endDropout(at(0), at(1))
    charts.startDropout(at(2))
    charts.clear()
    assert charts.pointCount() == 0
    assert charts.bandCount() == 1 and charts.activeBandCount() == 1
    receive, send = charts.bandRegions(at(2))
    assert receive in itemsOf(charts.receivePlot) and send in itemsOf(charts.sendPlot)



def testTheTrafficWindowCanChangeWhileRunning(qtbot) -> None:
    from datetime import timedelta

    charts = TrafficChartsWidget()
    qtbot.addWidget(charts)
    start = datetime(2026, 12, 18, 7, 0, 0)
    for second in range(0, 601, 10):
        charts.addSample(
            TrafficSample(start + timedelta(seconds=second), "Wi-Fi", 10.0, 2.0, 0, 0, 10.0, 2.0)
        )

    charts.setWindowMinutes(1)

    assert charts.windowSeconds == 60
    left, right = charts.receivePlot.viewRange()[0]
    assert right - left == pytest.approx(60, abs=1)
    assert min(charts.receiveSeries.times) >= charts._latest - 120 - 1e-6


def testTheTrafficChartsGiveTheirOneZoomBarToTheTab(qtbot) -> None:
    charts = TrafficChartsWidget()
    qtbot.addWidget(charts)
    layout = charts.layout()

    assert layout.count() == 1
    assert layout.itemAt(0).widget() is charts.graphics
    assert charts.zoomBar is charts.zoom.bar
    assert charts.zoom.plots == [charts.receivePlot, charts.sendPlot]
    assert charts.sendPlot.getViewBox().linkedView(0) is charts.receivePlot.getViewBox()
