"""Small helpers shared by the log tests."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta
from pathlib import Path

from netScope.models.probeResult import ProbeResult

startTime = datetime(2026, 12, 17, 8, 0, 0)


def readCsv(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.reader(handle))


def makeRound(
    time: datetime, router: bool = True, cloudflare: bool = True, google: bool = True
) -> list[ProbeResult]:
    def one(name: str, address: str, ok: bool) -> ProbeResult:
        return ProbeResult(
            time, name, address, ok, 20.0 if ok else None, None if ok else "Timed out"
        )

    return [
        one("Router", "192.168.0.1", router),
        one("Cloudflare", "1.1.1.1", cloudflare),
        one("Google", "8.8.8.8", google),
    ]


def secondsAfterStart(seconds: float) -> datetime:
    return startTime + timedelta(seconds=seconds)
