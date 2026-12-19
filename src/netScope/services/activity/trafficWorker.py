"""Background thread that measures network traffic once a second.

Reading the counters is quick, but doing it on a timer off the window's
thread keeps the window free and the timing steady. Samples go to the
window through signals.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Protocol

from PySide6.QtCore import QObject, QThread, Signal

from netScope import appConfig
from netScope.models.trafficSample import TrafficSample
from netScope.services.activity.trafficService import TrafficSampler

logger = logging.getLogger(__name__)

minimumWaitSeconds = 0.05
adapterUnavailableText = "The network adapter is not available."


class Sampler(Protocol):
    def sample(self) -> TrafficSample | None: ...
    def setAdapter(self, adapterName: str) -> None: ...
    def reset(self) -> None: ...


class TrafficWorker(QThread):
    """Takes one traffic sample per interval until requestStop() is called."""

    # One TrafficSample.
    sampleRecorded = Signal(object)
    # Text saying the adapter is missing or cannot be read. Sent once until it is back.
    adapterUnavailable = Signal(str)
    # Plain-language text about an unexpected problem. Sent once per streak of errors.
    workerError = Signal(str)

    def __init__(
        self,
        sampler: Sampler | None = None,
        intervalSeconds: float = appConfig.activityPollIntervalSeconds,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._sampler: Sampler = sampler if sampler is not None else TrafficSampler()
        self._intervalSeconds = max(minimumWaitSeconds, float(intervalSeconds))
        self._stopEvent = threading.Event()
        self._wakeEvent = threading.Event()
        self._lock = threading.Lock()
        self._pendingAdapter: str | None = None
        self._resetRequested = False

    def requestStop(self) -> None:
        """Ask the thread to finish. It wakes up at once, even in the middle of a wait."""
        self._stopEvent.set()
        self._wakeEvent.set()

    def setAdapter(self, adapterName: str) -> None:
        """Watch another adapter (or "auto"). Safe from the window's thread: the worker
        switches itself before its next sample, starting a fresh session."""
        with self._lock:
            self._pendingAdapter = adapterName
        self._wakeEvent.set()

    def requestReset(self) -> None:
        """Start the session totals and peaks again. Safe from the window's thread."""
        with self._lock:
            self._resetRequested = True

    def run(self) -> None:
        errorReported = False
        unavailableReported = False
        while not self._stopEvent.is_set():
            startedAt = time.monotonic()
            try:
                unavailableReported = self._takeOneSample(unavailableReported)
                errorReported = False
            except Exception as error:  # noqa: BLE001 - the thread must keep going
                logger.exception("Traffic sample failed")
                if not errorReported:
                    errorReported = True
                    self.workerError.emit(f"Reading the network traffic failed: {error}")
            self._waitForNextSample(startedAt)

    def _takeOneSample(self, unavailableReported: bool) -> bool:
        self._applyPendingChanges()
        sample = self._sampler.sample()
        if sample is None:
            if not unavailableReported:
                self.adapterUnavailable.emit(adapterUnavailableText)
            return True
        self.sampleRecorded.emit(sample)
        return False

    def _applyPendingChanges(self) -> None:
        """Runs on the worker thread, so the sampler is only ever touched from here."""
        with self._lock:
            adapter, self._pendingAdapter = self._pendingAdapter, None
            reset, self._resetRequested = self._resetRequested, False
        if adapter is not None:
            self._sampler.setAdapter(adapter)
        elif reset:
            self._sampler.reset()

    def _waitForNextSample(self, startedAt: float) -> None:
        while not self._stopEvent.is_set():
            waitSeconds = self._intervalSeconds - (time.monotonic() - startedAt)
            if waitSeconds <= 0:
                return
            if self._wakeEvent.wait(waitSeconds):
                self._wakeEvent.clear()  # woken early: check stop and pending changes
