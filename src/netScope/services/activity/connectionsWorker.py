"""Background thread that refreshes the list of active connections every 2 seconds."""

from __future__ import annotations

import logging
import threading
from typing import Protocol

from PySide6.QtCore import QObject, QThread, Signal

from netScope import appConfig
from netScope.models.connectionEntry import ConnectionEntry
from netScope.services.activity.connectionsService import ConnectionsService
from netScope.services.activity.hostLookupService import HostLookupService

logger = logging.getLogger(__name__)

minimumWaitSeconds = 0.05


class SnapshotSource(Protocol):
    def snapshot(self) -> list[ConnectionEntry]: ...


class ConnectionsWorker(QThread):
    """Takes a snapshot of the connections per interval until requestStop()."""

    # A list of ConnectionEntry.
    connectionsUpdated = Signal(object)
    # Plain-language text about an unexpected problem. Sent once per streak of errors.
    workerError = Signal(str)

    def __init__(
        self,
        service: SnapshotSource | None = None,
        intervalSeconds: float = appConfig.activityConnectionsPollSeconds,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._service: SnapshotSource = service if service is not None else ConnectionsService()
        self._intervalSeconds = max(minimumWaitSeconds, float(intervalSeconds))
        self._stopEvent = threading.Event()

    def requestStop(self) -> None:
        """Ask the thread to finish. It wakes up at once, even in the middle of a wait."""
        self._stopEvent.set()

    def run(self) -> None:
        errorReported = False
        try:
            while not self._stopEvent.is_set():
                try:
                    self.connectionsUpdated.emit(self._service.snapshot())
                    errorReported = False
                except Exception as error:  # noqa: BLE001 - the thread must keep going
                    logger.exception("Reading the connections failed")
                    if not errorReported:
                        errorReported = True
                        self.workerError.emit(f"Reading the active connections failed: {error}")
                self._stopEvent.wait(self._intervalSeconds)
        finally:
            lookup = getattr(self._service, "hostLookup", None)
            if isinstance(lookup, HostLookupService):
                lookup.shutdown()
