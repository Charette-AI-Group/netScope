"""Tests for the saved test interval."""

from __future__ import annotations

import pytest

from netScope import appConfig
from netScope.services import probeIntervalService, settingsService


def testTheDefaultIsOneSecond() -> None:
    assert appConfig.defaultProbeIntervalSeconds == 1.0
    assert probeIntervalService.loadInterval() == 1.0


def testASavedIntervalComesBack() -> None:
    assert probeIntervalService.saveInterval(2.5) == 2.5

    assert probeIntervalService.loadInterval() == 2.5


@pytest.mark.parametrize("bad", ["fast", "", "nan", "inf", -1, 0, 0.1, 100000])
def testAnInvalidSavedValueGoesBackToTheDefault(bad) -> None:
    settingsService.writeValue(probeIntervalService.intervalKey, bad)

    assert probeIntervalService.loadInterval() == appConfig.defaultProbeIntervalSeconds


def testSavingKeepsTheValueInsideTheAllowedRange() -> None:
    assert probeIntervalService.saveInterval(0.0) == appConfig.minProbeIntervalSeconds
    assert probeIntervalService.saveInterval(9999) == appConfig.maxProbeIntervalSeconds
    assert probeIntervalService.saveInterval(float("nan")) == appConfig.defaultProbeIntervalSeconds
