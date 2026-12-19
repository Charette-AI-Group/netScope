"""Where the log files go: Documents\\NetScope by default, or the folder the user chose.

Documents comes from Qt, so a Documents folder moved to OneDrive is found too.
The chosen folder is saved in the app settings under logFolderKey.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QStandardPaths

from netScope import appConfig
from netScope.services import settingsService

logFolderKey = "logging/folder"


def defaultLogFolder() -> Path:
    """Documents\\NetScope for this Windows user (the folder is not created here)."""
    documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    base = Path(documents) if documents else Path.home() / "Documents"
    return base / appConfig.logSubfolderName


def loadLogFolder() -> Path:
    """The saved log folder, or the default when none is saved."""
    value = settingsService.openSettings().value(logFolderKey, "")
    if isinstance(value, str) and value.strip():
        return Path(value.strip())
    return defaultLogFolder()


def saveLogFolder(folder: Path | str | None) -> None:
    """Remember a log folder. None or "" goes back to the default."""
    settingsService.writeValue(logFolderKey, "" if folder is None else str(folder))


def ensureLogFolder(folder: Path) -> Path:
    """Create the folder if it is missing, and return it."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    return folder
