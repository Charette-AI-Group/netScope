"""Tests for saving which network was in use when a dropout happened."""

from __future__ import annotations

import os
from datetime import timedelta

from logTestHelpers import makeRound, readCsv, secondsAfterStart

from netScope.models.activeNetwork import ActiveNetworkInfo
from netScope.models.dropout import Dropout
from netScope.services import dropoutHistoryService as history
from netScope.services.connectionLogger import ConnectionLogger
from netScope.services.dropoutDetector import DropoutDetector
from netScope.services.dropoutLogService import DropoutLog, upgradeDropoutsHeader
from netScope.services.monitorWorker import connectedNetworkName
from netScope.ui.monitor.monitorView import MonitorView

oldHeader = "Event,Start Time,End Time,Duration (s),Router Answering,Note\n"
oldRows = (
    "Started,2026-12-18 09:14:03.581,,,,\n"
    "Ended,2026-12-18 09:14:03.581,2026-12-18 09:14:08.632,5.1,No,\n"
    "Started,2026-12-18 09:14:10.646,,,,\n"
    "Ended,2026-12-18 09:14:10.646,2026-12-18 09:14:13.684,3.0,No,\n"
)
nemo = ActiveNetworkInfo("NemoStarlink", "Wi-Fi", "192.168.1.1", True)
offline = ActiveNetworkInfo()


def down(second: int):
    return makeRound(secondsAfterStart(second), cloudflare=False, google=False)


def up(second: int):
    return makeRound(secondsAfterStart(second))


def testNetworkNameIsShortAndReadable() -> None:
    assert connectedNetworkName(nemo) == "NemoStarlink"
    ethernet = ActiveNetworkInfo("", "Ethernet", "192.168.0.1", True)
    assert connectedNetworkName(ethernet) == "Ethernet"
    assert connectedNetworkName(offline) == ""


def testADropoutKeepsTheLastConnectedNetworkWhenWindowsSaysOffline() -> None:
    detector = DropoutDetector()
    detector.setNetworkName("NemoStarlink")
    detector.feedRound(down(1))
    detector.setNetworkName("")  # Windows reports Offline during the dropout
    started = detector.feedRound(down(2))
    ended = detector.feedRound(up(4))

    assert started is not None and started.dropout.networkName == "NemoStarlink"
    assert ended is not None and ended.dropout.networkName == "NemoStarlink"


def testANetworkLearnedDuringADropoutIsSavedWhenItEnds() -> None:
    detector = DropoutDetector()
    detector.feedRound(down(1))
    started = detector.feedRound(down(2))
    detector.setNetworkName("homeFrancois")
    ended = detector.feedRound(up(4))

    assert started is not None and started.dropout.networkName == ""
    assert ended is not None and ended.dropout.networkName == "homeFrancois"


def testTheNetworkIsWrittenAndReadBack(tmp_path) -> None:
    logger = ConnectionLogger(tmp_path, retentionDays=0)
    logger.setNetworkName("NemoStarlink")
    for results in (up(0), down(1), down(2), down(3), up(4)):
        logger.handleRound(results)

    rows = readCsv(tmp_path / "netScope-dropouts.csv")
    assert rows[0][-1] == "Network"
    assert [row[-1] for row in rows[1:]] == ["NemoStarlink", "NemoStarlink"]
    (record,) = history.readDropouts(tmp_path)
    assert record.networkName == "NemoStarlink"


def testAnOldFileWithoutNetworkReadsWithAnEmptyNetwork(tmp_path) -> None:
    (tmp_path / "netScope-dropouts.csv").write_text(oldHeader + oldRows, encoding="utf-8-sig")

    records = history.readDropouts(tmp_path, newestFirst=False)

    assert len(records) == 2
    assert [record.networkName for record in records] == ["", ""]
    assert records[0].durationSeconds == 5.1


def testNewRowsAppendedToAnOldFileKeepTheirNetwork(tmp_path) -> None:
    path = tmp_path / "netScope-dropouts.csv"
    path.write_text(oldHeader + oldRows, encoding="utf-8-sig")
    log = DropoutLog(tmp_path)
    start = secondsAfterStart(100)

    log.writeDropout(Dropout(start, networkName="NemoStarlink"))
    end = start + timedelta(seconds=4)
    log.writeDropout(
        Dropout(start, end, 4, 0, 4, networkName="NemoStarlink")
    )

    rows = readCsv(path)
    assert rows[0][-1] == "Network" and len(rows[0]) == 7
    assert len(rows) == 7  # header + 4 old rows + 2 new rows
    assert [row[-1] for row in rows[1:5]] == ["", "", "", ""]
    records = history.readDropouts(tmp_path, newestFirst=False)
    assert [record.networkName for record in records] == ["NemoStarlink", "", ""]
    assert not (tmp_path / "netScope-dropouts.csv.upgrade").exists()


def testALockedOldFileIsLeftAloneAndUpgradedLater(tmp_path, monkeypatch) -> None:
    path = tmp_path / "netScope-dropouts.csv"
    path.write_text(oldHeader + oldRows, encoding="utf-8-sig")
    before = path.read_bytes()
    realReplace = os.replace

    def locked(*args, **kwargs):
        raise PermissionError("open in Excel")

    monkeypatch.setattr(os, "replace", locked)
    log = DropoutLog(tmp_path)
    assert log.writeDropout(Dropout(secondsAfterStart(100), networkName="NemoStarlink")) is False
    assert path.read_bytes() == before

    monkeypatch.setattr(os, "replace", realReplace)
    assert log.flush() is True
    rows = readCsv(path)
    assert rows[0][-1] == "Network"
    assert rows[-1][-1] == "NemoStarlink"
    assert len(rows) == 6


def testUpgradeDoesNothingToAFileThatAlreadyHasNetwork(tmp_path) -> None:
    log = DropoutLog(tmp_path)
    log.writeDropout(Dropout(secondsAfterStart(0), networkName="NemoStarlink"))
    path = tmp_path / "netScope-dropouts.csv"
    before = path.read_bytes()

    assert upgradeDropoutsHeader(path) is True
    assert path.read_bytes() == before


def testTheMonitorRemembersTheNetworkBeforeGoingOffline(qtbot, tmp_path, monkeypatch) -> None:
    from netScope.services import logFolderService
    from netScope.services.monitorWorker import MonitorWorker

    class DownRound:
        def run(self):
            return down(1)

    def factory(folder, interval) -> MonitorWorker:
        return MonitorWorker(DownRound(), ConnectionLogger(folder, retentionDays=0), 0.05)

    # The worker's own startup reading must not depend on this PC's network.
    monkeypatch.setattr(
        "netScope.services.monitorWorker.ActiveNetworkService.read", lambda self: offline
    )
    logFolderService.saveLogFolder(tmp_path / "logs")
    view = MonitorView(workerFactory=factory)
    qtbot.addWidget(view)
    view.setActiveNetwork(nemo)
    view.setActiveNetwork(offline)

    view.startLogging()
    logFile = tmp_path / "logs" / "netScope-dropouts.csv"
    qtbot.waitUntil(lambda: logFile.exists(), timeout=5000)
    view.stopLogging()
    qtbot.waitUntil(lambda: not view.isRunning, timeout=5000)

    records = history.readDropouts(tmp_path / "logs")
    assert records and all(record.networkName == "NemoStarlink" for record in records)

