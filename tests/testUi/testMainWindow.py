"""Smoke tests for the main window."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QDialog

from netScope import appConfig
from netScope.services import logFolderService, themeService
from netScope.ui.mainWindow import MainWindow
from netScope.ui.widgets.fullWidthTabWidget import FullWidthTabWidget, accentBar


def testMainWindowOpens(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    mainWindow.show()

    assert mainWindow.isVisible()
    assert mainWindow.windowTitle() == "NetScope – PC Network Activity Monitor"
    assert mainWindow.statusBar().currentMessage() == "Stopped"


def testThereAreThreeTabsWithActivityFirst(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    tabs = mainWindow.mainTabs
    assert mainWindow.centralWidget() is tabs
    assert tabs.objectName() == "mainTabs"
    assert tabs.count() == 3
    assert tabs.tabText(0) == "Activity Monitoring"
    assert tabs.tabText(1) == "Dropouts Monitoring"
    assert tabs.tabText(2) == "Logs Review"
    assert tabs.widget(0) is mainWindow.activityView
    assert tabs.widget(1) is mainWindow.monitorView
    assert tabs.widget(2) is mainWindow.logsReviewView
    assert tabs.currentIndex() == 0


def testTheMainTabsAreFullWidth(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    assert isinstance(mainWindow.mainTabs, FullWidthTabWidget)
    assert mainWindow.mainTabs.property("topLevelTabs") is True


def testTheActiveTabIsHighlighted(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    style = mainWindow.mainTabs.styleSheet()
    assert "QTabBar::tab:selected" in style
    assert f"border-top: {accentBar}px solid" in style
    assert "font-weight: bold" in style


def testTheDropoutsTabHasThreeButtonsAndTheChart(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    view = mainWindow.mainTabs.widget(1)
    assert view is mainWindow.monitorView
    assert view.startStopButton.text() == "Start Logging"
    assert view.dropoutsButton.text() == "Dropouts"
    assert view.openFolderButton.text() == "Open Log Folder"
    assert view.chart is not None


def testTheDropoutsButtonOpensTheDropoutsWindow(qtbot, tmp_path) -> None:
    logFolderService.saveLogFolder(tmp_path / "logs")
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    qtbot.mouseClick(mainWindow.monitorView.dropoutsButton, Qt.MouseButton.LeftButton)

    dialog = mainWindow.monitorView.dropoutsDialog
    assert dialog is not None and dialog.isVisible()
    assert dialog.summaryLabel.text() == "No dropouts recorded yet."


def testClosingTheWindowStopsTheMonitor(qtbot, monkeypatch) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    calls: list[str] = []
    monkeypatch.setattr(mainWindow.monitorView, "shutdown", lambda: calls.append("shutdown"))

    mainWindow.show()
    mainWindow.close()

    assert calls == ["shutdown"]


def testMenuBarStructure(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    menuTitles = [action.text() for action in mainWindow.menuBar().actions()]
    assert menuTitles == ["&File", "&Settings", "&Help"]

    fileItems = [a.text() for a in mainWindow.fileMenu.actions() if not a.isSeparator()]
    assert fileItems == ["&New", "&Open...", "&Save", "E&xit"]
    assert any(a.isSeparator() for a in mainWindow.fileMenu.actions())

    helpItems = [a.text() for a in mainWindow.helpMenu.actions() if not a.isSeparator()]
    assert helpItems == ["&Theme", "User &Manual...", "&About"]


def testSettingsMenuOpensTheSettingsWindow(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    assert [a.text() for a in mainWindow.settingsMenu.actions()] == ["&Settings..."]
    assert mainWindow.settingsAction.shortcut() == QKeySequence("Ctrl+,")


class FakeSettingsDialog:
    answer = QDialog.DialogCode.Accepted

    def __init__(self, parent) -> None:
        self.parent = parent

    def exec(self):
        return FakeSettingsDialog.answer


def testSavingSettingsAppliesThemAndSaysSo(qtbot, monkeypatch) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    applied: list[bool] = []
    monkeypatch.setattr("netScope.ui.mainWindow.SettingsDialog", FakeSettingsDialog)
    monkeypatch.setattr(FakeSettingsDialog, "answer", QDialog.DialogCode.Accepted)
    monkeypatch.setattr(mainWindow.monitorView, "applySettings", lambda: applied.append(True))

    mainWindow.settingsAction.trigger()

    assert applied == [True]
    assert mainWindow.statusBar().currentMessage() == "Settings saved."


def testCancellingSettingsChangesNothing(qtbot, monkeypatch) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    applied: list[bool] = []
    monkeypatch.setattr("netScope.ui.mainWindow.SettingsDialog", FakeSettingsDialog)
    monkeypatch.setattr(FakeSettingsDialog, "answer", QDialog.DialogCode.Rejected)
    monkeypatch.setattr(mainWindow.monitorView, "applySettings", lambda: applied.append(True))

    mainWindow.onSettings()

    assert applied == []
    assert mainWindow.statusBar().currentMessage() == "Stopped"


def testThemeMenuOffersSystemLightDark(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    labels = [a.text() for a in mainWindow.themeMenu.actions()]
    assert labels == ["Use &System Theme", "&Light", "&Dark"]
    assert all(a.isCheckable() for a in mainWindow.themeMenu.actions())
    assert mainWindow.themeGroup.isExclusive()
    # Following Windows is the default.
    assert mainWindow.themeActions[themeService.systemTheme].isChecked()


def testChoosingDarkAppliesAndRemembersIt(qtbot, observableColorScheme) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    mainWindow.themeActions[themeService.darkTheme].trigger()

    # The window's own job: remember the choice and say so.
    assert themeService.loadTheme() == themeService.darkTheme
    assert "Dark theme applied" in mainWindow.statusBar().currentMessage()
    # Whether Qt then paints dark is only observable on some platforms.
    if observableColorScheme:
        assert themeService.currentColorScheme() == Qt.ColorScheme.Dark


def testSavedThemeIsRestoredOnNextLaunch(qtbot) -> None:
    first = MainWindow()
    qtbot.addWidget(first)
    first.themeActions[themeService.lightTheme].trigger()

    reopened = MainWindow()
    qtbot.addWidget(reopened)

    assert reopened.themeActions[themeService.lightTheme].isChecked()


def testFirstRunUsesTheDefaultSize(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    assert mainWindow.size().width() == appConfig.defaultWindowWidth
    assert mainWindow.size().height() == appConfig.defaultWindowHeight


def testPositionAndSizeAreRestoredOnNextLaunch(qtbot) -> None:
    first = MainWindow()
    qtbot.addWidget(first)
    first.show()
    first.setGeometry(140, 120, 640, 480)
    expected = first.geometry()
    first.close()

    reopened = MainWindow()
    qtbot.addWidget(reopened)
    reopened.show()

    assert reopened.size() == expected.size()
    # The offscreen test screen is only 800 px wide. A window wider than the screen is
    # moved by Qt when it is restored, so the position is only checked when it fits.
    if reopened.frameGeometry().width() <= reopened.screen().availableGeometry().width():
        assert reopened.pos() == first.pos()


def testFileMenuPlaceholdersUpdateStatus(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    mainWindow.newAction.trigger()
    assert mainWindow.statusBar().currentMessage() == "File > New selected"

    mainWindow.openAction.trigger()
    assert mainWindow.statusBar().currentMessage() == "File > Open selected"

    mainWindow.saveAction.trigger()
    assert mainWindow.statusBar().currentMessage() == "File > Save selected"


def testAboutOpensTheDialogAndReportsADonation(qtbot, monkeypatch) -> None:
    """The About text itself is covered in testAboutDialog."""
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    monkeypatch.setattr("netScope.ui.mainWindow.showAbout", lambda parent: True)

    mainWindow.onHelpAbout()

    assert "donation page" in mainWindow.statusBar().currentMessage()


def openedUrls(monkeypatch) -> list[str]:
    """Collect what the app asked the desktop to open, and say it worked."""
    opened: list[str] = []
    monkeypatch.setattr(
        "netScope.ui.mainWindow.QDesktopServices.openUrl",
        lambda url: opened.append(url.toString()) or True,
    )
    return opened


def testManualHasTheStandardHelpShortcut(qtbot) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)

    assert mainWindow.manualAction.shortcut() == QKeySequence.StandardKey.HelpContents


def testTheStubManualShipsWithTheTemplate() -> None:
    """Without it the menu item would fail the first time anybody clicked it."""
    assert appConfig.manualPath.exists()
    assert appConfig.manualPath.read_text(encoding="utf-8").strip()


def testTheUserManualOpensTheWebsite() -> None:
    """Help > User Manual prefers the published website."""
    assert appConfig.manualUrl == "https://charette-ai-group.github.io/netScope/"


def testTheLocalCopyIsOpenedWhenNothingIsPublished(qtbot, monkeypatch) -> None:
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    opened = openedUrls(monkeypatch)

    mainWindow.openManual(publishedIsReachable=False)

    assert len(opened) == 1
    assert opened[0].startswith("file:")
    assert opened[0].endswith("README.md")
    assert "local copy" in mainWindow.statusBar().currentMessage()


def testThePublishedCopyWinsWhenItAnswers(qtbot, monkeypatch) -> None:
    """Set manualUrl and the behaviour switches, with no other change."""
    monkeypatch.setattr(appConfig, "manualUrl", "https://example.invalid/manual")
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    opened = openedUrls(monkeypatch)

    mainWindow.openManual(publishedIsReachable=True)

    assert opened == ["https://example.invalid/manual"]
    assert "browser" in mainWindow.statusBar().currentMessage()


def testAMissingManualLeavesTheReaderAnAddress(qtbot, monkeypatch, tmp_path) -> None:
    """Nothing opened, so the path has to be readable somewhere."""
    monkeypatch.setattr(appConfig, "manualPath", tmp_path / "gone.md")
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    openedUrls(monkeypatch)
    shown: list[str] = []
    monkeypatch.setattr(
        "netScope.ui.mainWindow.QMessageBox.information",
        lambda parent, title, text: shown.append(text),
    )

    mainWindow.openManual(publishedIsReachable=False)

    assert shown and "gone.md" in shown[0]
    assert "https://charette-ai-group.github.io/netScope/" in shown[0]


def testTheCheckRunsOffTheInterfaceThread(qtbot, monkeypatch) -> None:
    """A network probe can hang until its timeout; the window must not."""
    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    openedUrls(monkeypatch)

    with qtbot.waitSignal(mainWindow.manualAction.changed, timeout=5000):
        mainWindow.onHelpManual()
    # Disabled while the probe is in flight, so it cannot be started twice.
    assert not mainWindow.manualAction.isEnabled()

    assert mainWindow.manualWorker is not None
    mainWindow.manualWorker.wait(5000)
    qtbot.waitUntil(lambda: mainWindow.manualWorker is None, timeout=5000)
    assert mainWindow.manualAction.isEnabled()


def testADropoutFromTheDropoutsTabShowsOnBothActivityCharts(qtbot) -> None:
    from datetime import datetime, timedelta

    from netScope.models.dropout import Dropout, DropoutEvent, dropoutEnded, dropoutStarted

    mainWindow = MainWindow()
    qtbot.addWidget(mainWindow)
    charts = mainWindow.activityView.charts
    start = datetime(2026, 12, 18, 7, 0, 0)
    mainWindow.monitorView.onDropoutStateChanged(DropoutEvent(dropoutStarted, Dropout(start)))
    assert charts.bandCount() == 1 and charts.activeBandCount() == 1
    receive, send = charts.bandRegions(start)
    assert receive in charts.receivePlot.items and send in charts.sendPlot.items

    end = start + timedelta(seconds=5)
    mainWindow.monitorView.onDropoutStateChanged(DropoutEvent(dropoutEnded, Dropout(start, end)))
    assert charts.bandCount() == 1 and charts.activeBandCount() == 0
    assert charts.bandSpans() == [(start.timestamp(), end.timestamp())]
