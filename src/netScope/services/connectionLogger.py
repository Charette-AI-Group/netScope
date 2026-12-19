"""Put one probe round into the logs: every measurement, plus dropouts.

No threads and no Qt here; the window (step 3) will call handleRound() once a
round and stop() when logging stops. Old daily files are cleaned up on the
first round and again each time the day changes.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path

from netScope.models.dropout import Dropout, DropoutEvent
from netScope.models.probeResult import ProbeResult
from netScope.services import logRetentionService
from netScope.services.dropoutDetector import DropoutDetector
from netScope.services.dropoutLogService import DropoutLog
from netScope.services.measurementLogService import MeasurementLog
from netScope.services.pingService import localNow


class ConnectionLogger:
    """Measurements log + dropout detector + dropouts log + old file cleanup."""

    def __init__(
        self,
        folder: Path,
        detector: DropoutDetector | None = None,
        measurementLog: MeasurementLog | None = None,
        dropoutLog: DropoutLog | None = None,
        retentionDays: int | None = None,
    ) -> None:
        self.detector = detector or DropoutDetector()
        self.measurementLog = measurementLog or MeasurementLog(folder)
        self.dropoutLog = dropoutLog or DropoutLog(folder)
        # Days of daily files to keep; 0 = keep forever. Can be changed later (Settings menu).
        self.retentionDays = (
            logRetentionService.loadRetentionDays() if retentionDays is None else retentionDays
        )
        self._lastCleanupDay: date | None = None

    def setNetworkName(self, networkName: str) -> None:
        """The network in use now; a dropout remembers the last connected one."""
        self.detector.setNetworkName(networkName)

    def setFolder(self, folder: Path) -> None:
        """Send the next rows to another folder (for the Settings menu later)."""
        self.measurementLog.folder = Path(folder)
        self.dropoutLog.folder = Path(folder)
        self._lastCleanupDay = None  # clean up the new folder on the next round

    def setRetentionDays(self, retentionDays: int) -> None:
        """Change how many days of daily files to keep (0 = keep forever).
        Old files are checked again on the next round."""
        self.retentionDays = max(0, int(retentionDays))
        self._lastCleanupDay = None

    def handleRound(self, results: Sequence[ProbeResult]) -> DropoutEvent | None:
        """Log one round. Returns the dropout event (started / ended), if any.

        Both a start and an end of a dropout are written to the dropouts file.
        """
        if results:
            self._cleanUpIfNewDay(min(r.timestamp for r in results).date())
        self.measurementLog.writeRound(results)
        event = self.detector.feedRound(results)
        if event is not None:
            self.dropoutLog.writeDropout(event.dropout)
        return event

    def stop(self, stopTime: datetime | None = None) -> Dropout | None:
        """Logging stops: close a dropout still going on and write it. Returns it, if any."""
        dropout = self.detector.stop(stopTime or localNow())
        if dropout is not None:
            self.dropoutLog.writeDropout(dropout)
        self.measurementLog.flush()
        self.dropoutLog.flush()
        return dropout

    def cleanUpOldFiles(self, today: date) -> list[Path]:
        """Delete daily files older than retentionDays. Returns the files deleted."""
        self._lastCleanupDay = today
        return logRetentionService.deleteOldLogFiles(
            self.measurementLog.folder, self.retentionDays, today
        )

    def _cleanUpIfNewDay(self, today: date) -> None:
        if self._lastCleanupDay != today:
            self.cleanUpOldFiles(today)
