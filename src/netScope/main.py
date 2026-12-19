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
import traceback
from pathlib import Path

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


helperArgument = "--etw-helper"
selfTestArgument = "--selftest"


def runHelper(arguments: list[str]) -> int:
    """Run as the hidden Detailed Speeds helper: no window, no Qt."""
    from netScope.services.activity import etwHelperMain

    return etwHelperMain.main(arguments)


def runSelfTest(reportPath: str | None) -> int:
    """Check that a build has everything it needs, and report it.

    The bundled icon and user manual fail quietly at runtime if packaging
    drops them, so a build is checked before it is published.
    """
    # Any failure is written to the report and returns 1. An unhandled error
    # would open PyInstaller's error popup, which hangs an automatic build.
    try:
        import psutil  # noqa: F401
        import pyqtgraph  # noqa: F401

        from netScope.services.activity import etwHelperMain  # noqa: F401
        from netScope.ui.mainWindow import MainWindow  # noqa: F401

        iconFound = appConfig.iconFile.exists()
        manualFound = appConfig.manualPath.exists()
        report = "\n".join(
            [
                f"platform={sys.platform}",
                f"frozen={getattr(sys, 'frozen', False)}",
                f"version={appConfig.appVersion}",
                f"iconFile={appConfig.iconFile}",
                f"iconFound={iconFound}",
                f"manualPath={appConfig.manualPath}",
                f"manualFound={manualFound}",
            ]
        )
        ok = iconFound and manualFound
    except Exception:  # noqa: BLE001 - report it instead of showing a popup
        report = "selftest failed\n" + traceback.format_exc()
        ok = False
    if reportPath:
        try:
            Path(reportPath).write_text(report, encoding="utf-8")
        except OSError:
            ok = False
    return 0 if ok else 1


def main() -> int:
    # Checked first, before Qt or the splash screen: the helper has no window.
    if helperArgument in sys.argv[1:]:
        index = sys.argv.index(helperArgument, 1)
        return runHelper(sys.argv[1:index] + sys.argv[index + 1 :])
    if selfTestArgument in sys.argv[1:]:
        index = sys.argv.index(selfTestArgument, 1)
        reportPath = sys.argv[index + 1] if len(sys.argv) > index + 1 else None
        return runSelfTest(reportPath)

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
