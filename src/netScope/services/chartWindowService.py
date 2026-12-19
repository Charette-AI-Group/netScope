"""How many minutes the live charts show, remembered in the app settings."""

from __future__ import annotations

from netScope.models.monitorSettings import (
    MonitorSettings,
    clampChartWindowMinutes,
    defaultChartWindowMinutes,
    maxChartWindowMinutes,
    minChartWindowMinutes,
)
from netScope.services import settingsService

chartWindowKey = "monitoring/chartWindowMinutes"


def loadChartWindowMinutes() -> int:
    """The saved chart time window, or 5 when nothing valid is saved."""
    value = settingsService.openSettings().value(chartWindowKey, defaultChartWindowMinutes)
    try:
        minutes = int(str(value).strip())
    except (TypeError, ValueError):
        return defaultChartWindowMinutes
    if not minChartWindowMinutes <= minutes <= maxChartWindowMinutes:
        return defaultChartWindowMinutes
    return minutes


def saveChartWindowMinutes(minutes: int) -> int:
    """Remember the chart time window, kept inside 1 to 120. Returns what was saved."""
    try:
        saved = clampChartWindowMinutes(int(minutes))
    except (TypeError, ValueError):
        saved = defaultChartWindowMinutes
    settingsService.writeValue(chartWindowKey, saved)
    return saved


def loadMonitorSettings() -> MonitorSettings:
    return MonitorSettings(loadChartWindowMinutes())

