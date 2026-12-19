"""Background thread that checks the current network every couple of seconds."""

from __future__ import annotations

import logging
import threading
from typing import Protocol

from PySide6.QtCore import QObject, QThread, Signal

from netScope.models.activeNetwork import ActiveNetworkInfo
from netScope.services.activeNetworkService import ActiveNetworkService

logger = logging.getLogger(__name__)

checkIntervalSeconds = 2.0


class NetworkReader(Protocol):
    def read(self) -> ActiveNetworkInfo: ...


class ActiveNetworkWorker(QThread):
    """Reads the active network until requestStop(), also while monitoring is stopped."""

    # An ActiveNetworkInfo, sent only when it changed (and for the first reading).
    networkChanged = Signal(object)

    def __init__(
        self,
        service: NetworkReader | None = None,
        intervalSeconds: float = checkIntervalSeconds,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._service: NetworkReader = service if service is not None else ActiveNetworkService()
        self._intervalSeconds = max(0.05, float(intervalSeconds))
        self._stopEvent = threading.Event()

    def requestStop(self) -> None:
        self._stopEvent.set()

    def run(self) -> None:
        lastInfo: ActiveNetworkInfo | None = None
        while not self._stopEvent.is_set():
            try:
                info = self._service.read()
            except Exception:  # noqa: BLE001 - the thread must keep going
                logger.exception("Reading the current network failed")
                info = None
            if info is not None and info != lastInfo:
                lastInfo = info
                self.networkChanged.emit(info)
            self._stopEvent.wait(self._intervalSeconds)
