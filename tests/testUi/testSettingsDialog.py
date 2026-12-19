"""Tests for the Settings window. Settings go to a temp settings.ini (see conftest)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog

from netScope.services import (
    logFolderService,
    logRetentionService,
    probeIntervalService,
    settingsService,
)
from netScope.ui.settings import settingsDialog as settingsModule
from netScope.ui.settings.settingsDialog import SettingsDialog


@pytest.fixture(autouse=True)
def tempDefaultFolder(tmp_path, monkeypatch) -> Path:
    """Keep the real Documents\\NetScope out of every test."""
    default = tmp_path / "Documents" / "NetScope"
    monkeypatch.setattr(logFolderService, "defaultLogFolder", lambda: default)
    return default


@pytest.fixture
def warnings(monkeypatch) -> list[str]:
    shown: list[str] = []
    monkeypatch.setattr(SettingsDialog, "showWarning", lambda self, message: shown.append(message))
    return shown


def makeDialog(qtbot) -> SettingsDialog:
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)
    return dialog


def testTheWindowLooksRight(qtbot) -> None:
    dialog = makeDialog(qtbot)

    assert dialog.windowTitle() == "Settings"
    assert dialog.isModal()
    assert dialog.browseButton.text() == "Browse..."
    assert dialog.defaultButton.text() == "Use Default"
    assert dialog.saveButton.text() == "Save" and dialog.cancelButton.text() == "Cancel"
    assert "never deleted" in dialog.retentionNoteLabel.text()
    assert dialog.intervalSpin.minimum() == 0.5 and dialog.intervalSpin.maximum() == 60.0
    assert dialog.intervalSpin.singleStep() == 0.5 and dialog.intervalSpin.decimals() == 1
    assert dialog.retentionSpin.maximum() == 3650


def testTheDefaultsAreShownOnFirstRun(qtbot, tempDefaultFolder) -> None:
    dialog = makeDialog(qtbot)

    assert dialog.intervalSpin.value() == 1.0
    assert dialog.folderEdit.text() == str(tempDefaultFolder)
    assert dialog.retentionSpin.value() == 30


def testSavedValuesAreLoaded(qtbot, tmp_path) -> None:
    probeIntervalService.saveInterval(2.5)
    logFolderService.saveLogFolder(tmp_path / "logs")
    logRetentionService.saveRetentionDays(0)

    dialog = makeDialog(qtbot)

    assert dialog.intervalSpin.value() == 2.5
    assert dialog.folderEdit.text() == str(tmp_path / "logs")
    assert dialog.retentionSpin.value() == 0
    assert dialog.retentionSpin.text() == "Keep forever"


def testBrowseFillsInTheChosenFolder(qtbot, tmp_path, monkeypatch) -> None:
    dialog = makeDialog(qtbot)
    picked = tmp_path / "picked"
    monkeypatch.setattr(
        settingsModule.QFileDialog, "getExistingDirectory", lambda *args: str(picked)
    )

    dialog.browseButton.click()

    assert dialog.folderEdit.text() == str(picked)


def testCancellingBrowseChangesNothing(qtbot, monkeypatch) -> None:
    dialog = makeDialog(qtbot)
    before = dialog.folderEdit.text()
    monkeypatch.setattr(settingsModule.QFileDialog, "getExistingDirectory", lambda *args: "")

    dialog.browseButton.click()

    assert dialog.folderEdit.text() == before


def testUseDefaultPutsTheDefaultBack(qtbot, tmp_path, tempDefaultFolder) -> None:
    logFolderService.saveLogFolder(tmp_path / "elsewhere")
    dialog = makeDialog(qtbot)

    dialog.defaultButton.click()

    assert dialog.folderEdit.text() == str(tempDefaultFolder)


def testSaveStoresAllThreeAndCreatesTheFolder(qtbot, tmp_path, warnings) -> None:
    dialog = makeDialog(qtbot)
    dialog.intervalSpin.setValue(5.5)
    dialog.folderEdit.setText(str(tmp_path / "myLogs"))
    dialog.retentionSpin.setValue(90)

    dialog.saveButton.click()

    assert dialog.result() == QDialog.DialogCode.Accepted
    assert warnings == []
    assert probeIntervalService.loadInterval() == 5.5
    assert logFolderService.loadLogFolder() == tmp_path / "myLogs"
    assert logRetentionService.loadRetentionDays() == 90
    assert (tmp_path / "myLogs").is_dir()


def testSavingTheDefaultFolderSavesNoChoice(qtbot, tmp_path, tempDefaultFolder) -> None:
    logFolderService.saveLogFolder(tmp_path / "elsewhere")
    dialog = makeDialog(qtbot)
    dialog.defaultButton.click()

    dialog.saveButton.click()

    assert settingsService.openSettings().value(logFolderService.logFolderKey) == ""
    assert logFolderService.loadLogFolder() == tempDefaultFolder


def testKeepForeverIsSavedAsZero(qtbot) -> None:
    dialog = makeDialog(qtbot)
    dialog.retentionSpin.setValue(0)

    dialog.saveButton.click()

    assert logRetentionService.loadRetentionDays() == 0


def testCancelChangesNothing(qtbot, tmp_path) -> None:
    dialog = makeDialog(qtbot)
    dialog.intervalSpin.setValue(9.0)
    dialog.folderEdit.setText(str(tmp_path / "notSaved"))
    dialog.retentionSpin.setValue(7)

    dialog.cancelButton.click()

    assert dialog.result() == QDialog.DialogCode.Rejected
    assert probeIntervalService.loadInterval() == 1.0
    assert logRetentionService.loadRetentionDays() == 30
    assert not (tmp_path / "notSaved").exists()


@pytest.mark.parametrize("text", ["", "   ", "relative\\folder"])
def testAnEmptyOrPartialFolderIsRefused(qtbot, warnings, text) -> None:
    dialog = makeDialog(qtbot)
    dialog.intervalSpin.setValue(9.0)
    dialog.folderEdit.setText(text)

    dialog.saveButton.click()

    assert len(warnings) == 1
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert probeIntervalService.loadInterval() == 1.0  # nothing was saved


def testAFolderThatCannotBeCreatedIsRefused(qtbot, tmp_path, warnings) -> None:
    blocker = tmp_path / "aFile"
    blocker.write_text("x")
    dialog = makeDialog(qtbot)
    dialog.folderEdit.setText(str(blocker / "inside"))

    dialog.saveButton.click()

    assert len(warnings) == 1 and "cannot be used" in warnings[0]
    assert dialog.result() != QDialog.DialogCode.Accepted



def testTheChartWindowSettingIsShownAndSaved(qtbot) -> None:
    from netScope.services import chartWindowService

    dialog = makeDialog(qtbot)
    assert dialog.chartWindowSpin.value() == 5
    assert dialog.chartWindowSpin.minimum() == 1 and dialog.chartWindowSpin.maximum() == 120
    assert dialog.chartWindowSpin.suffix() == " min"

    dialog.chartWindowSpin.setValue(20)
    dialog.saveButton.click()
    assert chartWindowService.loadChartWindowMinutes() == 20

    again = makeDialog(qtbot)
    assert again.chartWindowSpin.value() == 20
