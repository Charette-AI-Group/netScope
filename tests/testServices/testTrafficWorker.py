"""Tests for the background traffic thread, with a fake sampler."""

from __future__ import annotations

import time
from datetime import datetime

from netScope.models.trafficSample import TrafficSample
from netScope.services.activity.trafficWorker import TrafficWorker, adapterUnavailableText


class FakeSampler:
    def __init__(self, missing: bool = False) -> None:
        self.missing = missing
        self.calls = 0
        self.adapters: list[str] = []
        self.resets = 0

    def sample(self):
        self.calls += 1
        if self.missing:
            return None
        return TrafficSample(datetime.now(), "Wi-Fi", 10.0, 2.0, 0, 0, 10.0, 2.0)

    def setAdapter(self, adapterName: str) -> None:
        self.adapters.append(adapterName)

    def reset(self) -> None:
        self.resets += 1


def stopAndWait(worker: TrafficWorker) -> None:
    worker.requestStop()
    assert worker.wait(5000)


def testItEmitsSamples(qtbot) -> None:
    sampler = FakeSampler()
    worker = TrafficWorker(sampler, 0.02)
    samples: list = []
    worker.sampleRecorded.connect(samples.append)
    worker.start()
    qtbot.waitUntil(lambda: len(samples) >= 3, timeout=5000)
    stopAndWait(worker)
    assert samples[0].receiveKbps == 10.0


def testStopIsPrompt(qtbot) -> None:
    worker = TrafficWorker(FakeSampler(), 30)
    worker.start()
    qtbot.wait(100)
    started = time.monotonic()
    stopAndWait(worker)
    assert time.monotonic() - started < 2.0


def testAMissingAdapterIsReportedOnce(qtbot) -> None:
    worker = TrafficWorker(FakeSampler(missing=True), 0.02)
    messages: list[str] = []
    samples: list = []
    worker.adapterUnavailable.connect(messages.append)
    worker.sampleRecorded.connect(samples.append)
    worker.start()
    qtbot.waitUntil(lambda: len(messages) >= 1, timeout=5000)
    qtbot.wait(200)
    stopAndWait(worker)
    assert messages == [adapterUnavailableText]
    assert samples == []


def testAnAdapterSwitchReachesTheSampler(qtbot) -> None:
    sampler = FakeSampler()
    worker = TrafficWorker(sampler, 0.02)
    worker.start()
    qtbot.waitUntil(lambda: sampler.calls >= 2, timeout=5000)
    worker.setAdapter("Ethernet")
    qtbot.waitUntil(lambda: sampler.adapters == ["Ethernet"], timeout=5000)
    stopAndWait(worker)


def testAResetReachesTheSampler(qtbot) -> None:
    sampler = FakeSampler()
    worker = TrafficWorker(sampler, 0.02)
    worker.start()
    qtbot.waitUntil(lambda: sampler.calls >= 2, timeout=5000)
    worker.requestReset()
    qtbot.waitUntil(lambda: sampler.resets == 1, timeout=5000)
    stopAndWait(worker)


def testASamplerErrorIsReportedOnceAndTheThreadGoesOn(qtbot) -> None:
    class BrokenSampler(FakeSampler):
        def sample(self):
            self.calls += 1
            raise RuntimeError("boom")

    sampler = BrokenSampler()
    worker = TrafficWorker(sampler, 0.02)
    errors: list[str] = []
    worker.workerError.connect(errors.append)
    worker.start()
    qtbot.waitUntil(lambda: sampler.calls >= 4, timeout=5000)
    stopAndWait(worker)
    assert len(errors) == 1
