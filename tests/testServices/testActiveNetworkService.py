"""Tests for the active network model, service and background thread."""

from __future__ import annotations

import time

from netScope.models.activeNetwork import ActiveNetworkInfo
from netScope.services.activeNetworkService import ActiveNetworkService
from netScope.services.activeNetworkWorker import ActiveNetworkWorker


def testDisplayTextShowsAdapterNameAndRouter() -> None:
    info = ActiveNetworkInfo("NemoStarlink", "Wi-Fi", "192.168.1.1", True)
    assert info.displayText() == "Wi-Fi — NemoStarlink (Router: 192.168.1.1)"


def testDisplayTextWithoutNameOrRouter() -> None:
    assert ActiveNetworkInfo("", "Ethernet", "192.168.0.1", True).displayText() == (
        "Ethernet (Router: 192.168.0.1)"
    )
    assert ActiveNetworkInfo("HomeNet", "Ethernet", "", True).displayText() == "Ethernet — HomeNet"
    assert ActiveNetworkInfo("Wi-Fi", "Wi-Fi", "10.0.0.1", True).displayText() == (
        "Wi-Fi (Router: 10.0.0.1)"
    )
    assert ActiveNetworkInfo().displayText() == "Offline"


def testServiceCombinesNameRouteAndAdapter() -> None:
    service = ActiveNetworkService(lambda: ["NemoStarlink"], lambda: ("192.168.1.1", "Wi-Fi"))
    assert service.read() == ActiveNetworkInfo("NemoStarlink", "Wi-Fi", "192.168.1.1", True)


def testServiceUsesTheNetworkWithInternetFirst() -> None:
    service = ActiveNetworkService(lambda: ["WithInternet", "Other"], lambda: ("", "Wi-Fi"))
    info = service.read()
    assert info.networkName == "WithInternet" and info.isConnected


def testServiceNeverRaisesAndFallsBack(monkeypatch) -> None:
    def broken():
        raise OSError("nope")

    monkeypatch.setattr(
        "netScope.services.activeNetworkService.findDefaultGateway", lambda: "192.168.0.1"
    )
    info = ActiveNetworkService(broken, broken).read()
    assert info == ActiveNetworkInfo("", "", "192.168.0.1", True)

    monkeypatch.setattr("netScope.services.activeNetworkService.findDefaultGateway", lambda: None)
    assert ActiveNetworkService(broken, broken).read().displayText() == "Offline"
    assert ActiveNetworkService(list, lambda: ("", "")).read().isConnected is False


def testRealWindowsReadingIsFastAndSafe() -> None:
    started = time.monotonic()
    info = ActiveNetworkService().read()
    assert time.monotonic() - started < 5.0
    assert isinstance(info.displayText(), str)


class FakeService:
    def __init__(self) -> None:
        self.info = ActiveNetworkInfo("A", "Wi-Fi", "1.1.1.1", True)

    def read(self) -> ActiveNetworkInfo:
        return self.info


def testWorkerReportsChangesOnlyAndStopsPromptly(qtbot) -> None:
    service = FakeService()
    worker = ActiveNetworkWorker(service, 0.02)
    got: list[ActiveNetworkInfo] = []
    worker.networkChanged.connect(got.append)
    worker.start()
    qtbot.waitUntil(lambda: len(got) >= 1, timeout=5000)
    qtbot.wait(200)
    assert len(got) == 1  # same network: not sent again
    service.info = ActiveNetworkInfo("B", "Wi-Fi", "192.168.1.1", True)
    qtbot.waitUntil(lambda: len(got) >= 2, timeout=5000)
    started = time.monotonic()
    worker.requestStop()
    assert worker.wait(5000)
    assert time.monotonic() - started < 2.0
    assert [i.networkName for i in got] == ["A", "B"]
