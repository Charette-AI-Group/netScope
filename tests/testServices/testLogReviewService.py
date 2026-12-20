"""Tests for reading daily ping CSV logs and overlapping dropouts."""

from __future__ import annotations

import csv
import math
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from netScope.models.dropout import Dropout
from netScope.models.probeResult import ProbeResult
from netScope.services.dropoutLogService import DropoutLog
from netScope.services.logsReview.logReviewService import listDailyLogFiles, loadLogFiles
from netScope.services.measurementLogService import MeasurementLog


def writeRound(
    log: MeasurementLog,
    when: datetime,
    router: float | None = 2.0,
    cloudflare: float | None = 22.0,
    google: float | None = 25.0,
) -> None:
    results = [
        ProbeResult(when, "Router", "192.168.0.1", router is not None, router),
        ProbeResult(when, "Cloudflare", "1.1.1.1", cloudflare is not None, cloudflare),
        ProbeResult(when, "Google", "8.8.8.8", google is not None, google),
    ]
    log.writeRound(results)


def testListDailyLogFilesFindsDailyFilesNewestFirstAndExcludesDropouts(tmp_path: Path) -> None:
    (tmp_path / "netScope-2026-12-17.csv").write_text("a\n", encoding="utf-8")
    (tmp_path / "netScope-2026-12-19.csv").write_text("a\n", encoding="utf-8")
    (tmp_path / "netScope-2026-12-18.csv").write_text("a\n", encoding="utf-8")
    (tmp_path / "netScope-dropouts.csv").write_text("a\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignore\n", encoding="utf-8")

    items = listDailyLogFiles(tmp_path)

    assert [item.label for item in items] == ["2026-12-19", "2026-12-18", "2026-12-17"]
    assert all(not item.isExternal for item in items)
    assert all(item.sizeBytes > 0 for item in items)


def testListDailyLogFilesOnMissingFolderReturnsEmpty(tmp_path: Path) -> None:
    assert listDailyLogFiles(tmp_path / "doesNotExist") == []


def testLoadSingleFileParsesTargetsAveragesAndFailedNaNs(tmp_path: Path) -> None:
    log = MeasurementLog(tmp_path)
    day = datetime(2026, 12, 19, 9, 0, 0)
    writeRound(log, day, router=2.0, cloudflare=20.0, google=30.0)
    writeRound(log, day + timedelta(seconds=1), router=4.0, cloudflare=None, google=20.0)

    path = tmp_path / "netScope-2026-12-19.csv"
    data = loadLogFiles([path])

    assert data.filePaths == [path]
    assert data.totalRows == 6
    assert list(data.series) == ["Router", "Cloudflare", "Google"]
    assert data.series["Router"].okCount == 2
    assert data.series["Router"].failCount == 0
    assert data.series["Router"].avgMs == pytest.approx(3.0)
    assert data.series["Cloudflare"].okCount == 1
    assert data.series["Cloudflare"].failCount == 1
    assert math.isnan(data.series["Cloudflare"].valuesMs[1])
    assert data.startTs == day.timestamp()
    assert data.endTs == (day + timedelta(seconds=1)).timestamp()


def testLoadMultipleFilesMergesChronologicallyAndInsertsGapNaNs(tmp_path: Path) -> None:
    log = MeasurementLog(tmp_path)
    day1 = datetime(2026, 12, 18, 23, 59, 0)
    day2 = datetime(2026, 12, 19, 8, 0, 0)  # > 30s gap across days
    writeRound(log, day1, router=2.0, cloudflare=20.0, google=22.0)
    writeRound(log, day1 + timedelta(seconds=1), router=2.5, cloudflare=21.0, google=23.0)
    writeRound(log, day2, router=3.0, cloudflare=25.0, google=27.0)

    path1 = tmp_path / "netScope-2026-12-18.csv"
    path2 = tmp_path / "netScope-2026-12-19.csv"
    # Pass out of order and duplicate path1 to verify sorting and deduplication.
    data = loadLogFiles([path2, path1, path1])

    assert len(data.filePaths) == 2
    router = data.series["Router"]
    # 2 points from day1 + 1 NaN gap separator + 1 point from day2 = 4 points
    assert len(router.timestamps) == 4
    assert router.timestamps == sorted(router.timestamps)
    assert math.isnan(router.valuesMs[2])
    assert router.valuesMs[3] == 3.0
    assert router.okCount == 3


def testLoadLogFilesHandlesUtf8Bom(tmp_path: Path) -> None:
    path = tmp_path / "netScope-2026-12-19.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Date Time", "Target", "Address", "Status", "Ping (ms)", "Error"])
        writer.writerow(["2026-12-19 10:00:00.000", "Router", "192.168.0.1", "OK", "1.5", ""])

    data = loadLogFiles([path])

    assert data.totalRows == 1
    assert data.series["Router"].avgMs == pytest.approx(1.5)


def testLoadLogFilesIncludesOnlyOverlappingDropouts(tmp_path: Path) -> None:
    log = MeasurementLog(tmp_path)
    day = datetime(2026, 12, 19, 10, 0, 0)
    for second in range(0, 61, 5):
        writeRound(log, day + timedelta(seconds=second))

    dropouts = DropoutLog(tmp_path)
    insideStart = day + timedelta(seconds=10)
    insideEnd = day + timedelta(seconds=20)
    outsideStart = day - timedelta(hours=2)
    outsideEnd = day - timedelta(hours=2) + timedelta(seconds=15)
    dropouts.writeDropout(Dropout(insideStart, insideEnd, 5, 5, 5, networkName="NemoStarlink"))
    dropouts.writeDropout(Dropout(outsideStart, outsideEnd, 5, 0, 5, networkName="homeFrancois"))

    data = loadLogFiles(
        [tmp_path / "netScope-2026-12-19.csv"],
        dropoutsFile=tmp_path / "netScope-dropouts.csv",
    )

    assert len(data.dropoutBands) == 1
    band = data.dropoutBands[0]
    assert band.startTs == insideStart.timestamp()
    assert band.endTs == insideEnd.timestamp()
    assert band.networkName == "NemoStarlink"
    assert band.routerAnswering == "Yes"
