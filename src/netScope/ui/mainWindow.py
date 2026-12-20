"""Main application window."""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import QUrl
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QDesktopServices,
    QKeySequence,
)
from PySide6.QtWidgets import QDialog, QMainWindow, QMessageBox

from netScope import appConfig
from netScope.services import chartWindowService, themeService, windowStateService
from netScope.services.activeNetworkWorker import ActiveNetworkWorker
from netScope.services.manualWorker import ManualWorker
from netScope.ui.activity.activityView import ActivityView
from netScope.ui.dialogs.aboutDialog import showAbout
from netScope.ui.dialogs.errorDialog import showError
from netScope.ui.logsReview.logsReviewView import LogsReviewView
from netScope.ui.monitor.monitorView import MonitorView
from netScope.ui.settings.settingsDialog import SettingsDialog
from netScope.ui.widgets.fullWidthTabWidget import FullWidthTabWidget
from netScope.ui.widgets.reportingView import ReportingView


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(appConfig.windowTitle)
        self.resize(appConfig.defaultWindowWidth, appConfig.defaultWindowHeight)
        self.manualWorker: ManualWorker | None = None

        self.buildMenuBar()

        # The window holds three tabs; the work lives in the views and services.
        self.mainTabs = FullWidthTabWidget()
        self.mainTabs.setObjectName("mainTabs")
        self.activityView = ActivityView()
        self.monitorView = MonitorView()
        self.logsReviewView = LogsReviewView()
        self.mainTabs.addTab(self.activityView, "Activity Monitoring")
        self.mainTabs.addTab(self.monitorView, "Dropouts Monitoring")
        self.mainTabs.addTab(self.logsReviewView, "Logs Review")
        self.setCentralWidget(self.mainTabs)
        self.connectView(self.activityView)
        self.connectView(self.monitorView)
        self.connectView(self.logsReviewView)
        self.mainTabs.currentChanged.connect(self.onMainTabChanged)
        self.monitorView.reportIdle()
        self.monitorView.dropoutEventOccurred.connect(self.activityView.onDropoutEvent)
        # Checks the current network in the background, also before Start is clicked.
        self.networkWorker = ActiveNetworkWorker(parent=self)
        self.networkWorker.networkChanged.connect(self.monitorView.setActiveNetwork)
        self.networkWorker.networkChanged.connect(self.activityView.setActiveNetwork)
        self.networkWorker.start()
        self.applyChartWindow()
        self.restoreWindow()

    def restoreWindow(self) -> None:
        """Reopen where the user left it; the defaults above stand on first run."""
        geometry = windowStateService.loadGeometry()
        if geometry is not None:
            self.restoreGeometry(geometry)
        state = windowStateService.loadState()
        if state is not None:
            self.restoreState(state)

    def buildMenuBar(self) -> None:
        # Menus are kept as attributes: features can extend them later, and it
        # prevents the Python wrappers from being garbage-collected.
        fileMenu = self.fileMenu = self.menuBar().addMenu("&File")

        self.newAction = QAction("&New", self)
        self.newAction.setShortcut(QKeySequence.StandardKey.New)
        self.newAction.triggered.connect(self.onFileNew)
        fileMenu.addAction(self.newAction)

        self.openAction = QAction("&Open...", self)
        self.openAction.setShortcut(QKeySequence.StandardKey.Open)
        self.openAction.triggered.connect(self.onFileOpen)
        fileMenu.addAction(self.openAction)

        self.saveAction = QAction("&Save", self)
        self.saveAction.setShortcut(QKeySequence.StandardKey.Save)
        self.saveAction.triggered.connect(self.onFileSave)
        fileMenu.addAction(self.saveAction)

        fileMenu.addSeparator()

        self.exitAction = QAction("E&xit", self)
        self.exitAction.setShortcut(QKeySequence("Ctrl+Q"))
        self.exitAction.triggered.connect(self.close)
        fileMenu.addAction(self.exitAction)

        settingsMenu = self.settingsMenu = self.menuBar().addMenu("&Settings")

        self.settingsAction = QAction("&Settings...", self)
        self.settingsAction.setShortcut(QKeySequence("Ctrl+,"))
        self.settingsAction.triggered.connect(self.onSettings)
        settingsMenu.addAction(self.settingsAction)

        helpMenu = self.helpMenu = self.menuBar().addMenu("&Help")

        self.themeMenu = helpMenu.addMenu("&Theme")
        self.themeGroup = QActionGroup(self)
        self.themeGroup.setExclusive(True)
        self.themeActions: dict[str, QAction] = {}
        activeTheme = themeService.loadTheme()
        for theme in themeService.themeChoices:
            action = QAction(themeService.themeLabels[theme], self)
            action.setCheckable(True)
            action.setChecked(theme == activeTheme)
            action.triggered.connect(partial(self.onThemeChosen, theme))
            self.themeGroup.addAction(action)
            self.themeMenu.addAction(action)
            self.themeActions[theme] = action

        helpMenu.addSeparator()

        self.manualAction = QAction("User &Manual...", self)
        self.manualAction.setShortcut(QKeySequence.StandardKey.HelpContents)  # F1
        self.manualAction.triggered.connect(self.onHelpManual)
        helpMenu.addAction(self.manualAction)

        self.aboutAction = QAction("&About", self)
        self.aboutAction.triggered.connect(self.onHelpAbout)
        helpMenu.addAction(self.aboutAction)

    def connectView(self, view: ReportingView) -> None:
        """Wire a view's status and failures into this window.

        Call this for every view you add. Status goes to the bar, failures go
        to a dialog, and the view is spared knowing which is which.
        """
        view.statusMessage.connect(self.showStatus)
        view.errorMessage.connect(self.showError)

    def showStatus(self, message: str) -> None:
        self.statusBar().showMessage(message)

    def showError(self, title: str, message: str) -> None:
        """Kept a method so tests can watch for it without a dialog opening."""
        showError(self, title, message)

    def onMainTabChanged(self, index: int) -> None:
        if self.mainTabs.widget(index) is self.logsReviewView:
            self.logsReviewView.ensureLoaded()

    def onSettings(self) -> None:
        """Open Settings; after Save the new values are used right away."""
        dialog = SettingsDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.monitorView.applySettings()
            self.logsReviewView.onLogFolderChanged()
            self.applyChartWindow()
            self.showStatus("Settings saved.")

    def applyChartWindow(self) -> None:
        """Show the saved number of minutes on the charts of both tabs."""
        minutes = chartWindowService.loadChartWindowMinutes()
        self.monitorView.setChartWindowMinutes(minutes)
        self.activityView.setChartWindowMinutes(minutes)

    def onThemeChosen(self, theme: str) -> None:
        themeService.saveTheme(theme)
        themeService.applyTheme(theme)
        if theme == themeService.systemTheme:
            self.showStatus("Theme follows the Windows setting.")
        else:
            self.showStatus(f"{theme.capitalize()} theme applied.")

    # Placeholder slots — replace the bodies with your app's file handling.
    def onFileNew(self) -> None:
        self.showStatus("File > New selected")

    def onFileOpen(self) -> None:
        self.showStatus("File > Open selected")

    def onFileSave(self) -> None:
        self.showStatus("File > Save selected")

    def onHelpManual(self) -> None:
        """Open the manual, preferring the published copy when there is one.

        Whether it is reachable has to be asked separately: openUrl reports
        that a browser launched, not that the page loaded. The ask can hang
        until its timeout, so it happens off this thread. With manualUrl empty
        - which is how a new app starts - the service answers no immediately
        and the local copy is used without touching the network.
        """
        if self.manualWorker is not None:
            return
        self.manualAction.setEnabled(False)
        self.showStatus("Looking for the manual...")
        worker = ManualWorker(parent=self)
        worker.resolved.connect(self.openManual)
        worker.finished.connect(self.onManualCheckFinished)
        self.manualWorker = worker
        worker.start()

    def openManual(self, publishedIsReachable: bool) -> None:
        if publishedIsReachable and QDesktopServices.openUrl(QUrl(appConfig.manualUrl)):
            self.showStatus("The manual is opening in your browser.")
            return
        local = appConfig.manualPath
        if local.exists() and QDesktopServices.openUrl(QUrl.fromLocalFile(str(local))):
            self.showStatus(f"Opening the local copy, {local}")
            return
        # Leaving the reader with nothing is worse than making them copy a path.
        QMessageBox.information(
            self,
            "User Manual",
            "Could not open the manual. It is at:\n\n"
            f"{appConfig.manualUrl or '(nothing published)'}\n\n{local}",
        )

    def onManualCheckFinished(self) -> None:
        if self.manualWorker is not None:
            self.manualWorker.deleteLater()
            self.manualWorker = None
        self.manualAction.setEnabled(True)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.networkWorker.requestStop()
        self.networkWorker.wait(appConfig.workerStopWaitMs)
        # Stops the monitor thread and closes any open dropout in the logs.
        self.monitorView.shutdown()
        # Stops the traffic thread of the Activity Monitoring tab.
        self.activityView.shutdown()
        # Waits for any background log reader on the Logs Review tab.
        self.logsReviewView.shutdown()
        if self.manualWorker is not None:
            # Short, but a thread running into interpreter shutdown turns a
            # clean exit into a crash.
            self.manualWorker.wait(int(appConfig.manualTimeoutSeconds * 1000) + 1000)
        windowStateService.saveWindow(self.saveGeometry(), self.saveState())
        super().closeEvent(event)

    def onHelpAbout(self) -> None:
        if showAbout(self):
            self.showStatus("Thank you - the donation page is opening in your browser.")
