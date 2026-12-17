"""Remember where the main window was, and how big, between sessions.

What is stored is Qt's own saveGeometry() blob rather than x, y, width and
height. The blob also carries whether the window was maximized, the size to go
back to when it is un-maximized, and which screen it was on - and on the way
back in, restoreGeometry() pulls a window whose monitor has since been
unplugged back onto one that still exists. Four plain numbers would reopen a
window off-screen after a laptop leaves its dock.
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray

from netScope.services import settingsService

geometryKey = "window/geometry"
# Toolbar and dock layout. Empty in the template; it costs nothing to keep and
# an app that adds a dock gets its layout remembered without another change.
stateKey = "window/state"


def loadGeometry() -> QByteArray | None:
    return _loadBytes(geometryKey)


def loadState() -> QByteArray | None:
    return _loadBytes(stateKey)


def saveWindow(geometry: QByteArray, state: QByteArray) -> None:
    settingsService.writeValue(geometryKey, geometry)
    settingsService.writeValue(stateKey, state)


def _loadBytes(key: str) -> QByteArray | None:
    value = settingsService.openSettings().value(key)
    # Anything else - missing, or hand-edited into text - means first run.
    if isinstance(value, QByteArray) and not value.isEmpty():
        return value
    return None
