"""Settings for the monitoring charts - no Qt."""

from __future__ import annotations

from dataclasses import dataclass

defaultChartWindowMinutes = 5
minChartWindowMinutes = 1
maxChartWindowMinutes = 120


def clampChartWindowMinutes(minutes: int) -> int:
    """Keep the chart time window inside 1 to 120 minutes."""
    return min(max(int(minutes), minChartWindowMinutes), maxChartWindowMinutes)


@dataclass(frozen=True, slots=True)
class MonitorSettings:
    """The settings of the monitoring charts.

    chartWindowMinutes is how many minutes the live charts show (default 5).
    """

    chartWindowMinutes: int = defaultChartWindowMinutes

    def clamped(self) -> MonitorSettings:
        return MonitorSettings(clampChartWindowMinutes(self.chartWindowMinutes))

