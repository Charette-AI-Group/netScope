"""Background thread for loading one or more daily CSV log files without freezing the GUI."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal

from netScope.services.logsReview.logReviewService import loadLogFiles


class LogReviewWorker(QThread):
    """Reads CSV log files off the GUI thread and reports the parsed LogReviewData."""

    loaded = Signal(int, object)  # requestId, LogReviewData
    failed = Signal(int, str)  # requestId, errorMessage

    def __init__(
        self,
        paths: Sequence[Path],
        dropoutsFile: Path | None,
        requestId: int,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.paths = [Path(p) for p in paths]
        self.dropoutsFile = Path(dropoutsFile) if dropoutsFile is not None else None
        self.requestId = requestId

    def run(self) -> None:
        try:
            data = loadLogFiles(self.paths, dropoutsFile=self.dropoutsFile)
        except Exception as error:  # noqa: BLE001
            self.failed.emit(self.requestId, str(error))
            return
        self.loaded.emit(self.requestId, data)
