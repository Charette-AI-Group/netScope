"""Decide from probe rounds when the internet dropped and when it came back.

Pure logic: no files, no threads, no Qt. Feed it one round of results at a time.

Rule:
- The internet is "down" in a round when ALL internet targets failed
  (Cloudflare and Google). One of them answering means the internet is up.
- A dropout starts after 2 down rounds in a row (so one lost ping is not a
  dropout). Its start time is the time of the FIRST of those down rounds.
- It ends at the first round where an internet target answers again.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime

from netScope import appConfig
from netScope.models.dropout import Dropout, DropoutEvent, dropoutEnded, dropoutStarted
from netScope.models.probeResult import ProbeResult


def _addRound(dropout: Dropout, routerOk: bool | None) -> Dropout:
    return replace(
        dropout,
        failedRounds=dropout.failedRounds + 1,
        routerOkRounds=dropout.routerOkRounds + (1 if routerOk else 0),
        routerKnownRounds=dropout.routerKnownRounds + (0 if routerOk is None else 1),
    )


class DropoutDetector:
    """Keeps track of down rounds and reports when a dropout starts and ends."""

    def __init__(
        self,
        internetTargetNames: Sequence[str] = appConfig.internetTargetNames,
        routerTargetName: str = appConfig.routerTargetName,
        failedRoundsToStart: int = appConfig.dropoutFailedRoundsToStart,
    ) -> None:
        self.internetTargetNames = tuple(internetTargetNames)
        self.routerTargetName = routerTargetName
        self.failedRoundsToStart = max(1, failedRoundsToStart)
        self._downStreak: list[tuple[datetime, bool | None]] = []
        self._current: Dropout | None = None
        # Last network seen while connected. During a Wi-Fi dropout Windows can
        # already say "Offline", so the dropout keeps this earlier name.
        self._networkName = ""

    @property
    def currentDropout(self) -> Dropout | None:
        """The dropout going on right now, or None."""
        return self._current

    @property
    def isInDropout(self) -> bool:
        return self._current is not None

    def setNetworkName(self, networkName: str) -> None:
        """Remember the network in use now. An empty name (Offline) changes nothing."""
        name = networkName.strip()
        if not name:
            return
        self._networkName = name
        if self._current is not None and not self._current.networkName:
            self._current = replace(self._current, networkName=name)

    def _withNetwork(self, dropout: Dropout) -> Dropout:
        if dropout.networkName or not self._networkName:
            return dropout
        return replace(dropout, networkName=self._networkName)

    def feedRound(self, results: Sequence[ProbeResult]) -> DropoutEvent | None:
        """Give the detector one round. Returns an event when a dropout starts or ends."""
        internet = [r for r in results if r.targetName in self.internetTargetNames]
        if not internet:
            return None  # nothing to judge the internet by
        roundTime = min(r.timestamp for r in results)
        if any(r.success for r in internet):
            return self._internetUp(roundTime)
        return self._internetDown(roundTime, self._routerOk(results))

    def stop(self, stopTime: datetime) -> Dropout | None:
        """The app is stopping. Close the dropout going on (if any) and return it."""
        self._downStreak.clear()
        if self._current is None:
            return None
        ended = replace(self._withNetwork(self._current), end=stopTime, endedByStop=True)
        self._current = None
        return ended

    def _routerOk(self, results: Sequence[ProbeResult]) -> bool | None:
        for result in results:
            if result.targetName == self.routerTargetName:
                return result.success  # "router not found" counts as not answering
        return None

    def _internetUp(self, roundTime: datetime) -> DropoutEvent | None:
        self._downStreak.clear()
        if self._current is None:
            return None
        ended = replace(self._withNetwork(self._current), end=roundTime)
        self._current = None
        return DropoutEvent(dropoutEnded, ended)

    def _internetDown(self, roundTime: datetime, routerOk: bool | None) -> DropoutEvent | None:
        if self._current is not None:
            self._current = _addRound(self._current, routerOk)
            return None
        self._downStreak.append((roundTime, routerOk))
        if len(self._downStreak) < self.failedRoundsToStart:
            return None
        dropout = Dropout(start=self._downStreak[0][0], networkName=self._networkName)
        for _, streakRouterOk in self._downStreak:
            dropout = _addRound(dropout, streakRouterOk)
        self._downStreak.clear()
        self._current = dropout
        return DropoutEvent(dropoutStarted, dropout)
