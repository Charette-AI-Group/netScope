"""The splash screen, shown while the main window is imported and built.

Most of the wait at start is loading the main window, which brings in the
live chart library (pyqtgraph and numpy) - longer from a cold disk. Qt itself
is ready well before that, so the splash goes up first and the window is
imported afterwards. Importing the main window at module scope would spend
the whole wait before `main` runs, and leave nothing to show it with.

The splash is a frameless window of our own rather than Qt's QSplashScreen,
as in the 26activeControlBeam&Plate app, where it was chosen because
QSplashScreen was slow to appear.

Set the environment variable named by `appConfig.noSplashEnvVar` to 1 to
skip it, for screenshot tooling or anyone who finds it irritating.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPaintEvent, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from netScope import appConfig

# The icon's tile (tools/makeIcon.py): navy at the top, teal at the bottom.
backgroundTop = QColor("#1E3A8A")
backgroundBottom = QColor("#0E7490")
titleColour = QColor("#FFFFFF")
subtleColour = QColor("#C3E3EC")

splashWidth, splashHeight = 680, 240
artworkSize = 112
cornerRadius = 16
textLeft = 28 + artworkSize + 24


def splashDisabled() -> bool:
    return os.environ.get(appConfig.noSplashEnvVar, "") == "1"


def titleLines() -> tuple[str, str]:
    """The app name split at its dash: "NetScope" and "PC Network Activity Monitor".

    The whole name on one line would not fit beside the icon.
    """
    name, separator, rest = appConfig.appName.partition(" \u2013 ")
    return (name, rest) if separator else (appConfig.appName, "")


def titleFont() -> QFont:
    font = QFont()
    font.setPointSize(20)
    font.setWeight(QFont.Weight.Bold)
    return font


def subtitleFont() -> QFont:
    font = QFont()
    font.setPointSize(13)
    font.setWeight(QFont.Weight.DemiBold)
    return font


def artwork() -> QPixmap:
    """Drawn rather than loaded, so it needs no file beyond the icon."""
    pixmap = QPixmap(splashWidth, splashHeight)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    background = QLinearGradient(0, 0, 0, splashHeight)
    background.setColorAt(0.0, backgroundTop)
    background.setColorAt(1.0, backgroundBottom)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(background)
    painter.drawRoundedRect(0, 0, splashWidth, splashHeight, cornerRadius, cornerRadius)

    if appConfig.iconFile.is_file():
        # QIcon, not QPixmap: a .ico holds several sizes and QPixmap picks a
        # small one, which then has to be scaled *up*.
        icon = QIcon(str(appConfig.iconFile)).pixmap(artworkSize, artworkSize)
        if not icon.isNull():
            painter.drawPixmap(28, (splashHeight - icon.height()) // 2 - 16, icon)

    title, subtitle = titleLines()
    painter.setPen(titleColour)
    painter.setFont(titleFont())
    painter.drawText(textLeft, 100, title)

    painter.setFont(subtitleFont())
    painter.drawText(textLeft, 128, subtitle)

    painter.setPen(subtleColour)
    font = QFont()
    font.setPointSize(9)
    painter.setFont(font)
    painter.drawText(textLeft, 160, f"Version {appConfig.appVersion}")
    painter.drawText(textLeft, 178, appConfig.copyrightHolder)
    painter.end()
    return pixmap


class SplashWindow(QWidget):
    """The artwork, centred on screen, with a line of progress along the bottom."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            # Not decoration alone: this flag is also what makes the window
            # cheap to put up, and keeps it off the taskbar.
            | Qt.WindowType.SplashScreen,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setObjectName("splashWindow")
        self.pixmap = artwork()
        self.message = ""
        self.resize(splashWidth, splashHeight)
        self.centreOnScreen()

    def centreOnScreen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is not None:
            self.move(screen.availableGeometry().center() - self.rect().center())

    def showMessage(self, message: str) -> None:
        self.message = message
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.pixmap)
        if self.message:
            painter.setPen(subtleColour)
            font = painter.font()
            font.setPointSize(9)
            painter.setFont(font)
            painter.drawText(28, splashHeight - 22, self.message)
        painter.end()


def makeSplash() -> SplashWindow | None:
    """The splash, already shown, or None if it is switched off."""
    if splashDisabled():
        return None
    splash = SplashWindow()
    splash.show()
    QApplication.processEvents()  # painted now, not after the imports that follow
    return splash


def report(splash: SplashWindow | None, message: str) -> None:
    """Say what is happening, and let Qt actually paint it."""
    if splash is None:
        return
    splash.showMessage(message)
    QApplication.processEvents()


def finish(splash: SplashWindow | None, window: QWidget | None) -> None:
    """Take the splash down as the window appears, not a moment before."""
    if splash is not None:
        splash.close()
        splash.deleteLater()
        if window is not None:
            window.raise_()
            window.activateWindow()
