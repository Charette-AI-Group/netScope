"""Tests for applying the chart time window to both tabs."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog

from netScope.services import chartWindowService
from netScope.ui.mainWindow import MainWindow
from netScope.ui.settings.settingsDialog import SettingsDialog


def testStartupUsesTheSavedChartWindow(qtbot) -> None:
    chartWindowService.saveChartWindowMinutes(12)
    window = MainWindow()
    qtbot.addWidget(window)
    try:
        assert window.monitorView.chart.windowSeconds == 720
        assert window.activityView.charts.windowSeconds == 720
    finally:
        window.close()


def testSavingSettingsChangesBothCharts(qtbot, monkeypatch) -> None:
    window = MainWindow()
    qtbot.addWidget(window)

    def fakeExec(self) -> int:
        chartWindowService.saveChartWindowMinutes(3)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(SettingsDialog, "exec", fakeExec)
    try:
        window.onSettings()
        assert window.monitorView.chart.windowSeconds == 180
        assert window.activityView.charts.windowSeconds == 180
    finally:
        window.close()
