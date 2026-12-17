"""Tests for remembering the main window's position and size."""

from __future__ import annotations

from PySide6.QtCore import QByteArray

from netScope.services import settingsService, windowStateService


def testNothingIsRememberedOnFirstRun() -> None:
    assert windowStateService.loadGeometry() is None
    assert windowStateService.loadState() is None


def testSavedBytesComeBackUnchanged() -> None:
    geometry = QByteArray(b"\x01\xd9\xd0\xcb\x00\x03geometry")
    state = QByteArray(b"\x00\x00\x00\xffstate")

    windowStateService.saveWindow(geometry, state)

    assert windowStateService.loadGeometry() == geometry
    assert windowStateService.loadState() == state


def testAHandEditedValueIsTreatedAsFirstRun() -> None:
    """Somebody tidying settings.ini by hand must not stop the app opening."""
    settingsService.writeValue(windowStateService.geometryKey, "800x600")

    assert windowStateService.loadGeometry() is None
