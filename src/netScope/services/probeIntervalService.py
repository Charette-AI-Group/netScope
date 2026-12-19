"""How often the connection is tested (seconds), remembered in the app settings.

The Settings menu (a later step) will read and write it through this service.
"""

from __future__ import annotations

import math

from netScope import appConfig
from netScope.services import settingsService

intervalKey = "monitoring/intervalSeconds"


def isValidInterval(seconds: float) -> bool:
    return (
        math.isfinite(seconds)
        and appConfig.minProbeIntervalSeconds <= seconds <= appConfig.maxProbeIntervalSeconds
    )


def loadInterval() -> float:
    """The saved test interval, or the default when nothing valid is saved."""
    value = settingsService.openSettings().value(intervalKey, appConfig.defaultProbeIntervalSeconds)
    try:
        seconds = float(value)
    except TypeError, ValueError:
        return appConfig.defaultProbeIntervalSeconds
    return seconds if isValidInterval(seconds) else appConfig.defaultProbeIntervalSeconds


def saveInterval(seconds: float) -> float:
    """Remember an interval, kept inside the allowed range. Returns what was saved."""
    number = float(seconds)
    if not math.isfinite(number):
        number = appConfig.defaultProbeIntervalSeconds
    number = min(max(number, appConfig.minProbeIntervalSeconds), appConfig.maxProbeIntervalSeconds)
    settingsService.writeValue(intervalKey, number)
    return number
