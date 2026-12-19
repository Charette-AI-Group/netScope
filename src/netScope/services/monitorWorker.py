"""Background thread that tests the connection again and again and logs it.

Everything slow (pings, writing the log files) happens here, so the window
never freezes. Results go to the window through signals.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QObject, QThread, Signal

from netScope import appConfig
from netScope.models.activeNetwork import ActiveNetworkInfo
from netScope.models.dropout import DropoutEvent, dropoutEnded
from netScope.models.probeResult import ProbeResult
from netScope.services.activeNetworkService import ActiveNetworkService
from netScope.services.connectionLogger import ConnectionLogger
from netScope.services.probeRoundService import ProbeRound

logger = logging.getLogger(__name__)

# Even a wrong setting cannot make the worker spin without rest.
minimumWaitSeconds = 0.05


class RoundRunner(Protocol):
    def run(self) -> list[ProbeResult]: ...


class MonitorWorker(QThread):
    """Runs one probe round per interval until requestStop() is called."""

    # One finished round: a list of ProbeResult (Router, Cloudflare, Google).
    roundCompleted = Signal(list)
    # A DropoutEvent: a dropout started or ended (also when stopping closes one).
    dropoutStateChanged = Signal(object)
    # Plain-language text about an unexpected problem. Sent once per streak of errors.
    workerError = Signal(str)

    def __init__(
        self,
        probeRound: RoundRunner,
        connectionLogger: ConnectionLogger,
        intervalSeconds: float = appConfig.defaultProbeIntervalSeconds,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._probeRound = probeRound
        self._connectionLogger = connectionLogger
        self._intervalSeconds = max(minimumWaitSeconds, float(intervalSeconds))
        self._stopEvent = threading.Event()
        # Set to cut a wait short: on stop, or when the interval changes.
        self._wakeEvent = threading.Event()
        self._settingsLock = threading.Lock()
        self._pendingLogSettings: tuple[Path, int] | None = None
        self._pendingNetworkName: str | None = None
        self._networkWasRead = False

    @property
    def intervalSeconds(self) -> float:
        return self._intervalSeconds

    @intervalSeconds.setter
    def intervalSeconds(self, seconds: float) -> None:
        """Can be changed while running; a wait in progress is measured again at once."""
        self._intervalSeconds = max(minimumWaitSeconds, float(seconds))
        self._wakeEvent.set()

    def applyLogSettings(self, folder: Path, retentionDays: int) -> None:
        """New log folder and days to keep. Safe to call from the window's thread:
        the worker picks them up itself before its next round."""
        with self._settingsLock:
            self._pendingLogSettings = (Path(folder), int(retentionDays))

    def setNetworkName(self, networkName: str) -> None:
        """The network in use now. Safe to call from the window's thread: the
        worker picks it up itself before its next round."""
        with self._settingsLock:
            self._pendingNetworkName = networkName

    def requestStop(self) -> None:
        """Ask the thread to finish. It wakes up at once, even in the middle of a wait."""
        self._stopEvent.set()
        self._wakeEvent.set()

    def run(self) -> None:
        errorReported = False
        try:
            while not self._stopEvent.is_set():
                startedAt = time.monotonic()
                try:
                    self._runOneRound()
                    errorReported = False
                except Exception as error:  # noqa: BLE001 - the thread must keep going
                    logger.exception("Monitoring round failed")
                    if not errorReported:
                        errorReported = True
                        self.workerError.emit(f"A test round failed unexpectedly: {error}")
                self._waitForNextRound(startedAt)
        finally:
            self._closeOut()

    def _waitForNextRound(self, startedAt: float) -> None:
        while not self._stopEvent.is_set():
            waitSeconds = self._intervalSeconds - (time.monotonic() - startedAt)
            if waitSeconds <= 0:
                return
            if self._wakeEvent.wait(waitSeconds):
                self._wakeEvent.clear()  # woken early: check stop and the interval again

    def _applyPendingSettings(self) -> None:
        """Runs on the worker thread, so the logger is only ever touched from here."""
        with self._settingsLock:
            pending, self._pendingLogSettings = self._pendingLogSettings, None
        if pending is not None:
            folder, retentionDays = pending
            self._connectionLogger.setFolder(folder)
            self._connectionLogger.setRetentionDays(retentionDays)
            logger.info("Logging now to %s, keeping %s days", folder, retentionDays)

    def _applyPendingNetwork(self) -> None:
        with self._settingsLock:
            name, self._pendingNetworkName = self._pendingNetworkName, None
        if name is None and not self._networkWasRead:
            # No network news from the window yet: read it once ourselves.
            name = connectedNetworkName(ActiveNetworkService().read())
        self._networkWasRead = True
        if name:
            self._connectionLogger.setNetworkName(name)

    def _runOneRound(self) -> None:
        self._applyPendingSettings()
        self._applyPendingNetwork()
        results = self._probeRound.run()
        self.roundCompleted.emit(results)
        event = self._connectionLogger.handleRound(results)
        if event is not None:
            self.dropoutStateChanged.emit(event)

    def _closeOut(self) -> None:
        """Logging stops: write a dropout that is still open, and flush the files."""
        try:
            self._applyPendingSettings()
            self._applyPendingNetwork()
            dropout = self._connectionLogger.stop()
        except Exception as error:  # noqa: BLE001
            logger.exception("Could not close the logs")
            self.workerError.emit(f"The log files could not be closed cleanly: {error}")
            return
        if dropout is not None:
            self.dropoutStateChanged.emit(DropoutEvent(dropoutEnded, dropout))


def connectedNetworkName(info: ActiveNetworkInfo) -> str:
    """Short name of the network in use, for example "NemoStarlink" or "Ethernet".

    "" when the PC is offline, so an earlier connected name is kept.
    """
    if not info.isConnected:
        return ""
    return (info.networkName or info.adapterName).strip()


def createMonitorWorker(
    folder: Path,
    intervalSeconds: float,
    parent: QObject | None = None,
) -> MonitorWorker:
    """The real worker: real pings, logging into folder."""
    return MonitorWorker(ProbeRound(), ConnectionLogger(folder), intervalSeconds, parent)
