"""Tests for choosing and remembering the log folder."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QStandardPaths

from netScope.services import logFolderService


def testTheDefaultIsNetScopeInsideDocuments() -> None:
    documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)

    folder = logFolderService.defaultLogFolder()

    assert folder.name == "NetScope"
    assert folder.parent == Path(documents)


def testWithNothingSavedTheDefaultIsUsed() -> None:
    assert logFolderService.loadLogFolder() == logFolderService.defaultLogFolder()


def testASavedFolderComesBack(tmp_path) -> None:
    logFolderService.saveLogFolder(tmp_path / "MyLogs")

    assert logFolderService.loadLogFolder() == tmp_path / "MyLogs"


def testSavingNothingGoesBackToTheDefault(tmp_path) -> None:
    logFolderService.saveLogFolder(tmp_path)
    logFolderService.saveLogFolder(None)

    assert logFolderService.loadLogFolder() == logFolderService.defaultLogFolder()


def testEnsureLogFolderCreatesIt(tmp_path) -> None:
    folder = tmp_path / "a" / "NetScope"

    assert logFolderService.ensureLogFolder(folder) == folder
    assert folder.is_dir()
