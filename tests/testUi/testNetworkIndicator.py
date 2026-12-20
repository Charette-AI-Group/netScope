"""Tests for the Network indicator in the two tabs and the main window."""

from __future__ import annotations

from netScope.models.activeNetwork import ActiveNetworkInfo
from netScope.ui.activity.activityView import ActivityView
from netScope.ui.mainWindow import MainWindow
from netScope.ui.monitor.monitorView import MonitorView

nemo = ActiveNetworkInfo("NemoStarlink", "Wi-Fi", "192.168.1.1", True)


def testDropoutsTabShowsTheNetworkUnderTheButtons(qtbot) -> None:
    view = MonitorView()
    qtbot.addWidget(view)
    assert view.networkLabel.text() == "Network: ..."
    layout = view.layout()
    assert layout.indexOf(view.networkLabel) == 1  # under the button row, above the chart
    assert layout.indexOf(view.chart) == 2
    view.setActiveNetwork(nemo)
    assert view.networkLabel.text() == "Network: Wi-Fi — NemoStarlink (Router: 192.168.1.1)"
    assert view.networkLabel.font().bold()
    view.setActiveNetwork(ActiveNetworkInfo())
    assert view.networkLabel.text() == "Network: Offline"


def testActivityTabShowsTheNetworkInTheStatsLine(qtbot) -> None:
    view = ActivityView()
    qtbot.addWidget(view)
    view.setActiveNetwork(nemo)
    assert view.statsLabel.text().startswith("Network: Wi-Fi — NemoStarlink (Router: 192.168.1.1)")
    assert "Adapter: -" in view.statsLabel.text()
    view.showStats(None)
    assert "NemoStarlink" in view.statsLabel.text()  # kept when the numbers are reset


def testMainWindowChecksTheNetworkAndShowsItInBothTabs(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    qtbot.waitUntil(
        lambda: (
            window.monitorView.networkLabel.text() != "Network: ..."
            and window.activityView.statsLabel.text().startswith("Network: ")
            and "Network: ..." not in window.activityView.statsLabel.text()
        ),
        timeout=10000,
    )
    assert window.networkWorker.isRunning()
    window.close()
    assert not window.networkWorker.isRunning()
