"""Application entry point — wiring only.

The order here is deliberate. Qt is ready quickly, while importing the main
window (the live chart library pyqtgraph and numpy, and the views) takes
longer, especially from a cold disk. So the splash goes up first and the
window is imported afterwards: importing it at module scope would spend the
whole wait before `main` runs, and leave nothing to put on screen.
"""

from __future__ import annotations

import ctypes
import logging
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from netScope import appConfig
from netScope.services import themeService
from netScope.ui import splashScreen

logger = logging.getLogger(__name__)


def setWindowsAppUserModelId() -> None:
    """Give NetScope its own Windows taskbar identity so Windows shows its icon."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            appConfig.windowsAppUserModelId
        )
    except (AttributeError, OSError) as error:
        logger.debug("Could not set Windows AppUserModelID: %s", error)


def main() -> int:
    setWindowsAppUserModelId()
    app = QApplication(sys.argv)
    app.setApplicationName(appConfig.appName)
    app.setApplicationVersion(appConfig.appVersion)
    app.setOrganizationName(appConfig.organizationName)
    if appConfig.iconFile.exists():
        app.setWindowIcon(QIcon(str(appConfig.iconFile)))
    # Follows Windows unless the user picked an override under Help > Theme.
    themeService.applyTheme(themeService.loadTheme())

    # Up now, while Qt is the only thing loaded, and covering the import
    # below - which is where the wait is.
    splash = splashScreen.makeSplash()
    splashScreen.report(splash, "Loading the monitor and the charts...")

    from netScope.ui.mainWindow import MainWindow

    splashScreen.report(splash, "Building the window...")
    mainWindow = MainWindow()
    mainWindow.show()
    splashScreen.finish(splash, mainWindow)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
