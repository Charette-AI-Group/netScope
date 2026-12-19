"""Tests for measuring network traffic. Fake counters and a fake clock, no network needed."""

from __future__ import annotations

import pytest

from netScope.models.trafficSample import AdapterInfo
from netScope.services import settingsService
from netScope.services.activity import adapterSettingsService, trafficService
from netScope.services.activity.trafficService import TrafficSampler, kbps, pickDefaultAdapter


class FakeCounters:
    """Hands out the next (received, sent) pair on each call; None means gone."""

    def __init__(self, *values: tuple[int, int] | None) -> None:
        self.values = list(values)

    def __call__(self, adapterName: str) -> tuple[int, int] | None:
        return self.values.pop(0)


class FakeClock:
    def __init__(self, step: float = 1.0) -> None:
        self.now = 100.0
        self.step = step

    def __call__(self) -> float:
        value = self.now
        self.now += self.step
        return value


def sampler(*values, step: float = 1.0, **kwargs) -> TrafficSampler:
    return TrafficSampler(
        "Wi-Fi", countersProvider=FakeCounters(*values), clock=FakeClock(step), **kwargs
    )


def testKbpsMath() -> None:
    assert kbps(125_000, 1.0) == 1000.0
    assert kbps(62_500, 0.5) == 1000.0
    assert kbps(0, 1.0) == 0.0


def testTheFirstSampleOnlySetsTheStartingPoint() -> None:
    first = sampler((1000, 500)).sample()

    assert first is not None
    assert first.receiveKbps == 0.0 and first.sendKbps == 0.0
    assert first.sessionReceivedBytes == 0
    assert first.adapterName == "Wi-Fi"


def testRatesUseTheBytesAndTheTimeBetweenSamples() -> None:
    s = sampler((0, 0), (125_000, 12_500), step=1.0)
    s.sample()

    second = s.sample()

    assert second is not None
    assert second.receiveKbps == 1000.0
    assert second.sendKbps == 100.0


def testAHalfSecondGapDoublesTheRate() -> None:
    s = sampler((0, 0), (62_500, 0), step=0.5)
    s.sample()

    assert s.sample().receiveKbps == 1000.0


def testACounterResetIsClampedToZero() -> None:
    s = sampler((1_000_000, 500_000), (10, 5), (10 + 125_000, 5))
    s.sample()

    afterReset = s.sample()
    assert afterReset.receiveKbps == 0.0 and afterReset.sendKbps == 0.0
    assert afterReset.sessionReceivedBytes == 0

    later = s.sample()
    assert later.receiveKbps == 1000.0
    assert later.sessionReceivedBytes == 125_000


def testSessionTotalsAndPeaks() -> None:
    s = sampler((0, 0), (125_000, 1_000), (125_000 + 250_000, 1_500), (375_000 + 1_000, 1_600))
    s.sample()
    s.sample()
    s.sample()
    last = s.sample()

    assert last.sessionReceivedBytes == 376_000
    assert last.sessionSentBytes == 1_600
    assert last.peakReceiveKbps == 2000.0
    assert last.peakSendKbps == 8.0
    assert last.receiveKbps == 8.0


def testResetClearsEverything() -> None:
    s = sampler((0, 0), (125_000, 1_000), (125_000, 1_000), (250_000, 2_000))
    s.sample()
    s.sample()

    s.reset()
    first = s.sample()
    second = s.sample()

    assert first.receiveKbps == 0.0 and first.sessionReceivedBytes == 0
    assert second.receiveKbps == 1000.0
    assert second.sessionReceivedBytes == 125_000
    assert second.peakReceiveKbps == 1000.0


def testAMissingAdapterGivesNoneAndStartsCleanWhenBack() -> None:
    s = sampler((0, 0), (125_000, 0), None, (900_000, 0), (900_000 + 125_000, 0))
    s.sample()
    assert s.sample().receiveKbps == 1000.0

    assert s.sample() is None  # unplugged

    back = s.sample()  # back, only a new starting point
    assert back is not None and back.receiveKbps == 0.0
    assert back.sessionReceivedBytes == 125_000  # totals kept
    assert s.sample().receiveKbps == 1000.0


def testAutoUsesThePickedAdapter() -> None:
    s = TrafficSampler(
        "auto",
        countersProvider=FakeCounters((0, 0), (125_000, 0)),
        clock=FakeClock(),
        adapterPicker=lambda: "Wi-Fi",
    )
    s.sample()

    result = s.sample()

    assert result.adapterName == "Wi-Fi"
    assert s.resolvedAdapter == "Wi-Fi"


def testAutoWithNoAdapterGivesNone() -> None:
    s = TrafficSampler("auto", countersProvider=FakeCounters(), adapterPicker=lambda: None)

    assert s.sample() is None


def testAutoPicksAgainAfterTheAdapterDisappears() -> None:
    picks = iter(["Wi-Fi", "Ethernet"])
    s = TrafficSampler(
        "auto",
        countersProvider=FakeCounters((0, 0), None, (0, 0)),
        clock=FakeClock(),
        adapterPicker=lambda: next(picks),
    )
    s.sample()
    assert s.sample() is None

    assert s.sample().adapterName == "Ethernet"


def testSwitchingAdapterStartsAFreshSession() -> None:
    s = sampler((0, 0), (125_000, 0))
    s.sample()
    s.sample()

    s.setAdapter("Ethernet")

    assert s.adapterName == "Ethernet"


adapters = [
    AdapterInfo("Loopback Pseudo-Interface 1", True, 1073, "127.0.0.1"),
    AdapterInfo("Ethernet", False, 0, "169.254.117.247"),
    AdapterInfo("Bluetooth Network Connection", False, 3, "169.254.24.133"),
    AdapterInfo("VMware Network Adapter VMnet1", True, 100, "192.168.245.1"),
    AdapterInfo("Wi-Fi", True, 396, "192.168.0.143"),
    AdapterInfo("Ethernet 3", True, 1000, None),
]
traffic = {"Wi-Fi": 1_500_000_000, "VMware Network Adapter VMnet1": 0}


def testPickDefaultSkipsLoopbackDownAndNoAddressAdapters() -> None:
    assert pickDefaultAdapter(adapters, lambda name: traffic.get(name, 0)) == "Wi-Fi"


def testPickDefaultPrefersTheAdapterWithTraffic() -> None:
    busy = dict(traffic, **{"VMware Network Adapter VMnet1": 5_000_000_000})

    assert pickDefaultAdapter(adapters, lambda name: busy.get(name, 0)) == (
        "VMware Network Adapter VMnet1"
    )


def testPickDefaultPrefersPhysicalWhenNothingMovedYet() -> None:
    nothing: dict[str, int] = {}
    onlyVirtualFirst = [adapters[3], adapters[4]]

    assert pickDefaultAdapter(onlyVirtualFirst, lambda name: nothing.get(name, 0)) == "Wi-Fi"


def testPickDefaultReturnsNoneWhenNothingIsActive() -> None:
    assert pickDefaultAdapter(adapters[:3], lambda name: 0) is None
    assert pickDefaultAdapter([], lambda name: 0) is None


def testTheRealAdapterListHasNoLoopback() -> None:
    found = trafficService.listAdapters()

    assert all("loopback" not in a.name.lower() for a in found)


def testAdapterSettingDefaultsToAuto() -> None:
    assert adapterSettingsService.loadAdapter() == "auto"


@pytest.mark.parametrize("saved", ["Wi-Fi", "Ethernet 2"])
def testASavedAdapterComesBack(saved) -> None:
    adapterSettingsService.saveAdapter(saved)

    assert adapterSettingsService.loadAdapter() == saved


@pytest.mark.parametrize("value", [None, "", "auto", "   "])
def testSavingAutoGoesBackToAuto(value) -> None:
    adapterSettingsService.saveAdapter("Wi-Fi")
    adapterSettingsService.saveAdapter(value)

    assert adapterSettingsService.loadAdapter() == "auto"


def testABadSavedValueIsAuto() -> None:
    settingsService.writeValue(adapterSettingsService.adapterKey, "   ")

    assert adapterSettingsService.loadAdapter() == "auto"
