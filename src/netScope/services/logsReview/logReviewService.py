"""Read daily CSV ping logs and overlapping dropouts for the Logs Review tab."""

from __future__ import annotations

import csv
import logging
import math
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from netScope import appConfig
from netScope.models.logReviewData import (
    LogDropoutBand,
    LogFileItem,
    LogReviewData,
    TargetSeries,
)
from netScope.services import dropoutHistoryService, logRetentionService
from netScope.services.measurementLogService import statusOk

logger = logging.getLogger(__name__)

nan = float("nan")
defaultGapSeconds = 30.0
preferredTargetOrder = tuple(name for name, _ in appConfig.defaultProbeTargets)


def listDailyLogFiles(folder: Path) -> list[LogFileItem]:
    """Daily netScope-YYYY-MM-DD.csv files in folder, newest first.

    Excludes netScope-dropouts.csv and any file that does not match the daily pattern.
    """
    folder = Path(folder)
    if not folder.is_dir():
        return []
    found: list[tuple[str, LogFileItem]] = []
    for entry in folder.iterdir():
        if not entry.is_file():
            continue
        day = logRetentionService.dailyFileDate(entry)
        if day is None:
            continue
        try:
            size = entry.stat().st_size
        except OSError:
            size = 0
        label = day.isoformat()
        found.append((label, LogFileItem(path=entry, label=label, sizeBytes=size)))
    found.sort(key=lambda pair: (pair[0], pair[1].path.name), reverse=True)
    return [item for _, item in found]


def makeExternalFileItem(path: Path) -> LogFileItem:
    """Wrap a user-picked CSV file outside the default log folder."""
    path = Path(path)
    day = logRetentionService.dailyFileDate(path)
    label = day.isoformat() if day is not None else path.name
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    return LogFileItem(path=path, label=label, sizeBytes=size, isExternal=True)


def _parseTimestampFast(text: str) -> float | None:
    cleaned = text.strip()
    if not cleaned:
        return None
    try:
        return datetime.fromisoformat(cleaned).timestamp()
    except ValueError:
        try:
            return dropoutHistoryService.parseTimestamp(cleaned).timestamp()
        except dropoutHistoryService.MalformedRowError:
            return None


def _parsePingMs(statusText: str, pingText: str) -> tuple[bool, float]:
    if statusText.strip().lower() != statusOk.lower():
        return False, nan
    raw = pingText.strip()
    if not raw:
        return False, nan
    try:
        value = float(raw)
    except ValueError:
        return False, nan
    if not math.isfinite(value):
        return False, nan
    return True, value


def _dedupePaths(paths: Sequence[Path]) -> list[Path]:
    seen: set[Path] = set()
    unique: list[Path] = []
    for rawPath in paths:
        path = Path(rawPath)
        try:
            key = path.resolve()
        except OSError:
            key = path
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def _buildSeries(
    name: str,
    points: list[tuple[float, bool, float]],
    gapSeconds: float,
) -> TargetSeries:
    points.sort(key=lambda item: item[0])
    timestamps: list[float] = []
    valuesMs: list[float] = []
    okCount = 0
    failCount = 0
    okSum = 0.0
    prevTs: float | None = None

    for ts, isOk, value in points:
        if prevTs is not None and ts == prevTs:
            continue
        if prevTs is not None and ts - prevTs > gapSeconds:
            timestamps.append(prevTs + 0.5)
            valuesMs.append(nan)
        timestamps.append(ts)
        valuesMs.append(value if isOk else nan)
        if isOk:
            okCount += 1
            okSum += value
        else:
            failCount += 1
        prevTs = ts

    avgMs = (okSum / okCount) if okCount > 0 else None
    return TargetSeries(
        name=name,
        timestamps=timestamps,
        valuesMs=valuesMs,
        okCount=okCount,
        failCount=failCount,
        avgMs=avgMs,
    )


def _loadOverlappingDropouts(
    dropoutsFile: Path | None,
    startTs: float | None,
    endTs: float | None,
) -> list[LogDropoutBand]:
    if dropoutsFile is None or startTs is None or endTs is None:
        return []
    dropoutsFile = Path(dropoutsFile)
    if not dropoutsFile.is_file():
        return []
    try:
        records = dropoutHistoryService.readDropouts(
            folder=dropoutsFile.parent, newestFirst=False
        )
    except OSError as error:
        logger.warning("Could not read dropouts file %s: %s", dropoutsFile, error)
        return []

    bands: list[LogDropoutBand] = []
    for record in records:
        dStart = record.start.timestamp()
        if record.end is not None:
            dEnd = record.end.timestamp()
        elif record.durationSeconds is not None and record.durationSeconds > 0:
            dEnd = dStart + record.durationSeconds
        else:
            dEnd = dStart + 1.0
        if dEnd < dStart:
            dEnd = dStart
        if dEnd >= startTs and dStart <= endTs:
            bands.append(
                LogDropoutBand(
                    startTs=dStart,
                    endTs=dEnd,
                    networkName=record.networkName,
                    routerAnswering=record.routerAnswering,
                )
            )
    return bands


def loadLogFiles(
    paths: Sequence[Path],
    dropoutsFile: Path | None = None,
    gapSeconds: float = defaultGapSeconds,
) -> LogReviewData:
    """Read one or more daily CSV files, merge chronologically, and attach dropout bands."""
    uniquePaths = _dedupePaths(paths)
    if not uniquePaths:
        return LogReviewData()

    rawByTarget: dict[str, list[tuple[float, bool, float]]] = {}
    totalRows = 0
    minTs: float | None = None
    maxTs: float | None = None

    for path in uniquePaths:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                continue
            for row in reader:
                ts = _parseTimestampFast(row.get("Date Time") or "")
                target = (row.get("Target") or "").strip()
                if ts is None or not target:
                    continue
                isOk, value = _parsePingMs(row.get("Status") or "", row.get("Ping (ms)") or "")
                rawByTarget.setdefault(target, []).append((ts, isOk, value))
                totalRows += 1
                minTs = ts if minTs is None else min(minTs, ts)
                maxTs = ts if maxTs is None else max(maxTs, ts)

    orderedNames = [name for name in preferredTargetOrder if name in rawByTarget]
    for name in sorted(rawByTarget):
        if name not in orderedNames:
            orderedNames.append(name)

    series = {name: _buildSeries(name, rawByTarget[name], gapSeconds) for name in orderedNames}
    bands = _loadOverlappingDropouts(dropoutsFile, minTs, maxTs)
    return LogReviewData(
        filePaths=uniquePaths,
        series=series,
        dropoutBands=bands,
        startTs=minTs,
        endTs=maxTs,
        totalRows=totalRows,
    )
