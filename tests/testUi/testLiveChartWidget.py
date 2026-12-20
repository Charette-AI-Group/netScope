"""Tests for the live chart. It only draws, so these feed it sample rounds."""

from __future__ import annotations

import math
from datetime import datetime, timedelta

import pytest

from netScope.models.probeResult import ProbeResult
from netScope.ui.monitor.liveChartWidget import LiveChartWidget

base = datetime(2026, 12, 17, 8, 0, 0)


def sampleRound(second: float, router=2.0, cloudflare=22.0, google=21.0) -> list[ProbeResult]:
    time = base + timedelta(seconds=second)
    rows = []
    for name, address, ping in (
        ("Router", "192.168.0.1", router),
        ("Cloudflare", "1.1.1.1", cloudflare),
        ("Google", "8.8.8.8", google),
    ):
        rows.append(ProbeResult(time, name, address, ping is not None, ping))
    return rows


def makeChart(qtbot, **kwargs) -> LiveChartWidget:
    chart = LiveChartWidget(**kwargs)
    qtbot.addWidget(chart)
    return chart


def testThreeNamedLinesAreCreated(qtbot) -> None:
    chart = makeChart(qtbot)

    assert chart.seriesNames() == ["Router", "Cloudflare", "Google"]


def testRoundsAddPoints(qtbot) -> None:
    chart = makeChart(qtbot)

    chart.addRound(sampleRound(0))
    chart.addRound(sampleRound(1))

    assert chart.pointCount("Cloudflare") == 2
    assert chart.seriesValues("Cloudflare") == [22.0, 22.0]


def testAFailedPingIsAGapNotAZero(qtbot) -> None:
    chart = makeChart(qtbot)

    chart.addRound(sampleRound(0, google=None))

    assert math.isnan(chart.seriesValues("Google")[0])
    assert chart.seriesValues("Router") == [2.0]


def testOnlyRecentPointsAreKept(qtbot) -> None:
    chart = makeChart(qtbot, windowSeconds=10, keepSeconds=20)

    for second in range(100):
        chart.addRound(sampleRound(second))

    assert chart.pointCount("Router") <= 21


def testTheYAxisStartsAtZeroAndGrowsWithBigPings(qtbot) -> None:
    chart = makeChart(qtbot)

    chart.addRound(sampleRound(0, cloudflare=400.0))
    low, high = chart.plotItem.viewRange()[1]

    assert low == 0
    assert high >= 400


def testTheXAxisShowsTheLastFiveMinutes(qtbot) -> None:
    chart = makeChart(qtbot)

    chart.addRound(sampleRound(1000))
    left, right = chart.plotItem.viewRange()[0]

    assert round(right - left) == 300
    assert right == (base + timedelta(seconds=1000)).timestamp()


def testADropoutBandGrowsThenIsFinal(qtbot) -> None:
    chart = makeChart(qtbot)
    start = base + timedelta(seconds=5)

    chart.addRound(sampleRound(5, cloudflare=None, google=None))
    chart.startDropout(start)
    assert chart.bandCount() == 1 and chart.activeBandCount() == 1

    chart.addRound(sampleRound(9, cloudflare=None, google=None))
    region = list(chart._bands.values())[0].region
    assert region.getRegion() == (start.timestamp(), (base + timedelta(seconds=9)).timestamp())

    end = base + timedelta(seconds=10)
    chart.endDropout(start, end)
    assert chart.activeBandCount() == 0
    assert chart.bandSpans() == [(start.timestamp(), end.timestamp())]
    assert region.movable is False


def testEndingAnUnknownDropoutStillDrawsIt(qtbot) -> None:
    chart = makeChart(qtbot)

    chart.endDropout(base, base + timedelta(seconds=3))

    assert chart.bandCount() == 1 and chart.activeBandCount() == 0


def testOldBandsAreRemoved(qtbot) -> None:
    chart = makeChart(qtbot, windowSeconds=10, keepSeconds=20)
    chart.startDropout(base)
    chart.endDropout(base, base + timedelta(seconds=2))

    chart.addRound(sampleRound(500))

    assert chart.bandCount() == 0


def testClearEmptiesTheChart(qtbot) -> None:
    chart = makeChart(qtbot)
    chart.addRound(sampleRound(0))
    chart.startDropout(base)

    chart.clear()

    assert chart.pointCount("Router") == 0 and chart.bandCount() == 0


def testABreakAddsAGapInEveryLine(qtbot) -> None:
    chart = makeChart(qtbot)
    chart.addRound(sampleRound(0))

    chart.addBreak()

    assert all(math.isnan(chart.seriesValues(name)[-1]) for name in chart.seriesNames())


def testAnUnknownTargetGetsItsOwnLine(qtbot) -> None:
    chart = makeChart(qtbot, targetNames=["Router"])

    chart.addRound(sampleRound(0))

    assert chart.seriesNames() == ["Router", "Cloudflare", "Google"]


def testColoursFollowThePaletteWithoutErrors(qtbot) -> None:
    chart = makeChart(qtbot)

    chart.applyColors()



def testTheChartWindowCanChangeWhileRunning(qtbot) -> None:
    chart = makeChart(qtbot)
    for second in range(0, 601, 10):
        chart.addRound(sampleRound(second))
    assert chart.windowSeconds == 300

    chart.setWindowMinutes(2)

    assert chart.windowSeconds == 120
    left, right = chart.plotItem.viewRange()[0]
    assert right - left == pytest.approx(120, abs=1)
    firstTimes = [t for series in [chart._series["Cloudflare"]] for t in series.times]
    assert min(firstTimes) >= chart._latest - 240 - 1e-6

    chart.setWindowMinutes(10)
    left, right = chart.plotItem.viewRange()[0]
    assert chart.windowSeconds == 600
    assert right - left == pytest.approx(600, abs=1)


def testThePingChartGivesItsZoomBarToTheTab(qtbot) -> None:
    chart = makeChart(qtbot)
    layout = chart.layout()

    assert layout.count() == 1
    assert layout.itemAt(0).widget() is chart.plotWidget
    assert chart.zoomBar is chart.zoom.bar
    assert chart.zoomBar.resetZoomButton.text() == "Reset Zoom"
