"""One probe round: ping every target at the same time and collect the results.

The targets are pinged in parallel, so a round takes about as long as the
slowest single ping (at most the timeout), not the sum of them all.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from netScope import appConfig
from netScope.models.probeResult import ProbeResult, ProbeTarget
from netScope.services.gatewayService import findDefaultGateway
from netScope.services.pingService import PingService, localNow

logger = logging.getLogger(__name__)

routerNotFoundText = "Router address not found"

GatewayFinder = Callable[[], str | None]


class Pinger(Protocol):
    def ping(self, target: ProbeTarget, timeoutMs: int = ...) -> ProbeResult: ...


def defaultTargets() -> list[ProbeTarget]:
    """The targets from appConfig (Router, Cloudflare, Google)."""
    return [ProbeTarget(name, address) for name, address in appConfig.defaultProbeTargets]


class ProbeRound:
    """Pings a fixed list of targets each time run() is called."""

    def __init__(
        self,
        targets: Sequence[ProbeTarget] | None = None,
        pingService: Pinger | None = None,
        gatewayFinder: GatewayFinder | None = None,
        timeoutMs: int = appConfig.pingTimeoutMs,
    ) -> None:
        self.targets = list(targets) if targets is not None else defaultTargets()
        self.timeoutMs = timeoutMs
        self._pingService = pingService or PingService()
        self._gatewayFinder = gatewayFinder or findDefaultGateway

    def run(self) -> list[ProbeResult]:
        """Ping every target once. Results come back in the same order as the targets."""
        if not self.targets:
            return []
        resolvedTargets = self._resolveRouter(self.targets)
        with ThreadPoolExecutor(
            max_workers=len(resolvedTargets), thread_name_prefix="netScopeProbe"
        ) as pool:
            futures = [pool.submit(self._probeOne, target) for target in resolvedTargets]
            return [future.result() for future in futures]

    def _resolveRouter(self, targets: Sequence[ProbeTarget]) -> list[ProbeTarget]:
        """Swap the "auto" address for the router's real address (asked again every round,
        because it can change, for example after switching networks)."""
        if not any(target.address == appConfig.routerAutoAddress for target in targets):
            return list(targets)
        gateway = self._gatewayFinder() or ""
        return [
            ProbeTarget(target.name, gateway)
            if target.address == appConfig.routerAutoAddress
            else target
            for target in targets
        ]

    def _probeOne(self, target: ProbeTarget) -> ProbeResult:
        if not target.address:
            return _failedResult(target, routerNotFoundText)
        try:
            return self._pingService.ping(target, self.timeoutMs)
        except Exception as error:  # noqa: BLE001 - one bad target must not spoil the round
            logger.warning("Probe of %s failed unexpectedly: %s", target.name, error)
            return _failedResult(target, f"Ping error: {error}")


def _failedResult(target: ProbeTarget, errorText: str) -> ProbeResult:
    return ProbeResult(
        timestamp=localNow(),
        targetName=target.name,
        targetAddress=target.address,
        success=False,
        roundTripMs=None,
        errorText=errorText,
    )
