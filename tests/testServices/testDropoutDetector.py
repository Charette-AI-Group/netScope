"""Tests for the dropout rule (2 down rounds in a row; up at the first success)."""

from __future__ import annotations

from logTestHelpers import makeRound, secondsAfterStart

from netScope.models.dropout import dropoutEnded, dropoutStarted
from netScope.services.dropoutDetector import DropoutDetector


def feed(detector: DropoutDetector, second: int, **states: bool):
    return detector.feedRound(makeRound(secondsAfterStart(second), **states))


def testAllGoodMeansNoDropout() -> None:
    detector = DropoutDetector()

    assert [feed(detector, s) for s in range(5)] == [None] * 5
    assert not detector.isInDropout


def testASingleFailedRoundIsOnlyABlip() -> None:
    detector = DropoutDetector()

    assert feed(detector, 0, cloudflare=False, google=False) is None
    assert feed(detector, 1) is None
    assert not detector.isInDropout


def testOneInternetTargetAnsweringMeansTheInternetIsUp() -> None:
    detector = DropoutDetector()

    for second in range(5):
        assert feed(detector, second, cloudflare=False) is None
    assert not detector.isInDropout


def testTwoFailedRoundsInARowStartADropoutAtTheFirstOne() -> None:
    detector = DropoutDetector()

    assert feed(detector, 0, cloudflare=False, google=False) is None
    event = feed(detector, 1, cloudflare=False, google=False)

    assert event is not None and event.kind == dropoutStarted
    assert event.dropout.start == secondsAfterStart(0)
    assert event.dropout.end is None
    assert detector.isInDropout


def testTheDropoutEndsAtTheFirstSuccessWithItsDuration() -> None:
    detector = DropoutDetector()
    for second in range(4):
        feed(detector, second, cloudflare=False, google=False)

    event = feed(detector, 4, cloudflare=False)  # Google answers again

    assert event is not None and event.kind == dropoutEnded
    assert event.dropout.start == secondsAfterStart(0)
    assert event.dropout.end == secondsAfterStart(4)
    assert event.dropout.durationSeconds == 4.0
    assert event.dropout.failedRounds == 4
    assert not detector.isInDropout


def testRouterAnsweringMeansTheProblemIsPastTheRouter() -> None:
    detector = DropoutDetector()
    for second in range(3):
        feed(detector, second, router=True, cloudflare=False, google=False)

    event = feed(detector, 3)

    assert event is not None and event.dropout.routerAnswering == "Yes"


def testRouterDownMeansThePcSide() -> None:
    detector = DropoutDetector()
    for second in range(3):
        feed(detector, second, router=False, cloudflare=False, google=False)

    event = feed(detector, 3)

    assert event is not None and event.dropout.routerAnswering == "No"


def testRouterSometimesAnsweringIsPartly() -> None:
    detector = DropoutDetector()
    feed(detector, 0, router=True, cloudflare=False, google=False)
    feed(detector, 1, router=False, cloudflare=False, google=False)

    event = feed(detector, 2)

    assert event is not None and event.dropout.routerAnswering == "Partly"


def testABlipBetweenFailuresRestartsTheCount() -> None:
    detector = DropoutDetector()

    feed(detector, 0, cloudflare=False, google=False)
    feed(detector, 1)
    assert feed(detector, 2, cloudflare=False, google=False) is None
    event = feed(detector, 3, cloudflare=False, google=False)

    assert event is not None and event.dropout.start == secondsAfterStart(2)


def testStoppingDuringADropoutClosesIt() -> None:
    detector = DropoutDetector()
    feed(detector, 0, cloudflare=False, google=False)
    feed(detector, 1, cloudflare=False, google=False)

    dropout = detector.stop(secondsAfterStart(10))

    assert dropout is not None
    assert dropout.endedByStop is True
    assert dropout.durationSeconds == 10.0
    assert not detector.isInDropout


def testStoppingWithoutADropoutGivesNothing() -> None:
    detector = DropoutDetector()
    feed(detector, 0, cloudflare=False, google=False)  # only one bad round

    assert detector.stop(secondsAfterStart(1)) is None


def testARoundWithoutInternetTargetsIsIgnored() -> None:
    detector = DropoutDetector()
    routerOnly = makeRound(secondsAfterStart(0), router=False)[:1]

    assert detector.feedRound(routerOnly) is None
    assert detector.feedRound([]) is None
