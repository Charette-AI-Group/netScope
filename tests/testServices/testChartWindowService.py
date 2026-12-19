"""Tests for the saved chart time window."""

from __future__ import annotations

import pytest

from netScope.models.monitorSettings import MonitorSettings, clampChartWindowMinutes
from netScope.services import chartWindowService, settingsService


def testTheDefaultIsFiveMinutes() -> None:
    assert MonitorSettings().chartWindowMinutes == 5
    assert chartWindowService.loadChartWindowMinutes() == 5
    assert chartWindowService.loadMonitorSettings() == MonitorSettings(5)


def testASavedWindowComesBack() -> None:
    assert chartWindowService.saveChartWindowMinutes(15) == 15

    assert chartWindowService.loadChartWindowMinutes() == 15


def testSavingKeepsTheWindowInsideOneToOneHundredTwenty() -> None:
    assert chartWindowService.saveChartWindowMinutes(0) == 1
    assert chartWindowService.saveChartWindowMinutes(500) == 120
    assert clampChartWindowMinutes(-3) == 1
    assert MonitorSettings(999).clamped().chartWindowMinutes == 120


@pytest.mark.parametrize("bad", ["many", "", "2.5", 0, -4, 121, 1000])
def testAnInvalidSavedValueGoesBackToFive(bad) -> None:
    settingsService.writeValue(chartWindowService.chartWindowKey, bad)

    assert chartWindowService.loadChartWindowMinutes() == 5

