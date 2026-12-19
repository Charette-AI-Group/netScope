"""The Settings window: how often to test, where the logs go, and how long to keep them."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from netScope import appConfig
from netScope.models.monitorSettings import (
    maxChartWindowMinutes,
    minChartWindowMinutes,
)
from netScope.services import (
    chartWindowService,
    logFolderService,
    logRetentionService,
    probeIntervalService,
)

logger = logging.getLogger(__name__)

dialogTitle = "Settings"
keepForeverText = "Keep forever"
retentionNote = "0 keeps all daily files forever. The dropouts file is never deleted."
maxRetentionDays = 3650
emptyFolderText = "Please choose a log folder."
notFullPathText = "Please choose a full folder path, for example C:\\Logs\\NetScope."


class SettingsDialog(QDialog):
    """Modal window. Save checks the folder, then saves all three settings."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(dialogTitle)
        self.setModal(True)
        self.setMinimumWidth(520)

        self.intervalSpin = QDoubleSpinBox()
        self.intervalSpin.setObjectName("intervalSpin")
        self.intervalSpin.setRange(
            appConfig.minProbeIntervalSeconds, appConfig.maxProbeIntervalSeconds
        )
        self.intervalSpin.setSingleStep(0.5)
        self.intervalSpin.setDecimals(1)
        self.intervalSpin.setValue(probeIntervalService.loadInterval())

        self.folderEdit = QLineEdit(str(logFolderService.loadLogFolder()))
        self.folderEdit.setObjectName("folderEdit")
        self.browseButton = QPushButton("Browse...")
        self.browseButton.setObjectName("browseButton")
        self.browseButton.clicked.connect(self.onBrowseClicked)
        self.defaultButton = QPushButton("Use Default")
        self.defaultButton.setObjectName("defaultButton")
        self.defaultButton.clicked.connect(self.onUseDefaultClicked)
        folderRow = QHBoxLayout()
        folderRow.addWidget(self.folderEdit, stretch=1)
        folderRow.addWidget(self.browseButton)
        folderRow.addWidget(self.defaultButton)

        self.retentionSpin = QSpinBox()
        self.retentionSpin.setObjectName("retentionSpin")
        self.retentionSpin.setRange(0, maxRetentionDays)
        self.retentionSpin.setSpecialValueText(keepForeverText)
        self.retentionSpin.setValue(logRetentionService.loadRetentionDays())
        self.retentionNoteLabel = QLabel(retentionNote)
        self.retentionNoteLabel.setObjectName("retentionNoteLabel")
        self.retentionNoteLabel.setWordWrap(True)

        self.chartWindowSpin = QSpinBox()
        self.chartWindowSpin.setObjectName("chartWindowSpin")
        self.chartWindowSpin.setRange(minChartWindowMinutes, maxChartWindowMinutes)
        self.chartWindowSpin.setSuffix(" min")
        self.chartWindowSpin.setValue(chartWindowService.loadChartWindowMinutes())

        form = QFormLayout()
        form.addRow("Test every (seconds):", self.intervalSpin)
        form.addRow("Chart time window (minutes):", self.chartWindowSpin)
        form.addRow("Log folder:", folderRow)
        form.addRow("Keep daily log files (days):", self.retentionSpin)
        form.addRow("", self.retentionNoteLabel)

        self.buttonBox = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.saveButton = self.buttonBox.button(QDialogButtonBox.StandardButton.Save)
        self.saveButton.setText("Save")
        self.cancelButton = self.buttonBox.button(QDialogButtonBox.StandardButton.Cancel)
        self.cancelButton.setText("Cancel")
        self.buttonBox.accepted.connect(self.onSaveClicked)
        self.buttonBox.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.buttonBox)

    # ---- buttons ----

    def onBrowseClicked(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose Log Folder", self.folderEdit.text().strip()
        )
        if chosen:
            self.folderEdit.setText(str(Path(chosen)))

    def onUseDefaultClicked(self) -> None:
        self.folderEdit.setText(str(logFolderService.defaultLogFolder()))

    def onSaveClicked(self) -> None:
        if self.save():
            self.accept()

    # ---- saving ----

    def save(self) -> bool:
        """Check the folder and save everything. False (dialog stays open) if the folder
        cannot be used."""
        folder = self.checkedFolder()
        if folder is None:
            return False
        probeIntervalService.saveInterval(self.intervalSpin.value())
        # The default is saved as "no choice", so it keeps following a Documents folder
        # that Windows moves (for example to OneDrive).
        isDefault = folder == logFolderService.defaultLogFolder()
        logFolderService.saveLogFolder(None if isDefault else folder)
        logRetentionService.saveRetentionDays(self.retentionSpin.value())
        chartWindowService.saveChartWindowMinutes(self.chartWindowSpin.value())
        logger.info("Settings saved: folder %s", folder)
        return True

    def checkedFolder(self) -> Path | None:
        """The folder from the text box, created if needed, or None after a warning."""
        text = self.folderEdit.text().strip()
        if not text:
            self.showWarning(emptyFolderText)
            return None
        folder = Path(text)
        if not folder.is_absolute():
            self.showWarning(notFullPathText)
            return None
        try:
            logFolderService.ensureLogFolder(folder)
        except OSError as error:
            self.showWarning(f"This folder cannot be used for the logs:\n\n{folder}\n\n{error}")
            return None
        return folder

    def showWarning(self, message: str) -> None:
        """Kept a method so tests can watch for it without a box opening."""
        QMessageBox.warning(self, dialogTitle, message)
