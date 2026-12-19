"""Tests for one probe round (all targets pinged together). No network needed."""

from __future__ import annotations

import threading
from datetime import datetime

from netScope.models.probeResult import ProbeResult, ProbeTarget
from netScope.services.probeRoundService import ProbeRound, defaultTargets, routerNotFoundText


class FakePinger:
    def __init__(self, barrier: threading.Barrier | None = None) -> None:
        self.barrier = barrier
        self.calls: list[tuple[ProbeTarget, int]] = []
        self.lock = threading.Lock()

    def ping(self, target: ProbeTarget, timeoutMs: int = 1000) -> ProbeResult:
        with self.lock:
            self.calls.append((target, timeoutMs))
        if self.barrier is not None:
            self.barrier.wait()
        return ProbeResult(datetime(2026, 12, 17), target.name, target.address, True, 5.0)


def testDefaultTargetsAreRouterCloudflareAndGoogle() -> None:
    targets = defaultTargets()

    assert [target.name for target in targets] == ["Router", "Cloudflare", "Google"]
    assert [target.address for target in targets] == ["auto", "1.1.1.1", "8.8.8.8"]


def testTheRouterAddressIsFoundAutomatically() -> None:
    pinger = FakePinger()
    probeRound = ProbeRound(pingService=pinger, gatewayFinder=lambda: "192.168.1.1")

    results = probeRound.run()

    assert [result.targetName for result in results] == ["Router", "Cloudflare", "Google"]
    assert [result.targetAddress for result in results] == ["192.168.1.1", "1.1.1.1", "8.8.8.8"]
    assert all(result.success for result in results)


def testAMissingRouterIsAFailedResultAndTheOthersStillRun() -> None:
    pinger = FakePinger()
    probeRound = ProbeRound(pingService=pinger, gatewayFinder=lambda: None)

    results = probeRound.run()

    assert results[0].success is False
    assert results[0].errorText == routerNotFoundText
    assert results[1].success and results[2].success
    assert sorted(target.name for target, _ in pinger.calls) == ["Cloudflare", "Google"]


def testTargetsArePingedAtTheSameTime() -> None:
    """Each fake ping waits until all three have started; run one at a time, it would fail."""
    barrier = threading.Barrier(3, timeout=5)
    probeRound = ProbeRound(pingService=FakePinger(barrier), gatewayFinder=lambda: "10.0.0.1")

    results = probeRound.run()

    assert all(result.success for result in results)


def testTheTimeoutIsPassedToEveryPing() -> None:
    pinger = FakePinger()

    ProbeRound(pingService=pinger, gatewayFinder=lambda: "10.0.0.1", timeoutMs=750).run()

    assert {timeoutMs for _, timeoutMs in pinger.calls} == {750}


def testAPingThatRaisesDoesNotSpoilTheRound() -> None:
    class ExplodingPinger(FakePinger):
        def ping(self, target: ProbeTarget, timeoutMs: int = 1000) -> ProbeResult:
            if target.name == "Google":
                raise RuntimeError("unexpected")
            return super().ping(target, timeoutMs)

    results = ProbeRound(pingService=ExplodingPinger(), gatewayFinder=lambda: "10.0.0.1").run()

    assert [result.success for result in results] == [True, True, False]
    assert "unexpected" in (results[2].errorText or "")


def testNoTargetsGivesNoResults() -> None:
    assert ProbeRound(targets=[], pingService=FakePinger()).run() == []
