"""Generate the still images used by the docs/ website.

    .venv\\Scripts\\python.exe tools\\makeSiteImages.py

Writes docs/img/. The pictures are grabbed from a real MainWindow filled with
made-up sample data, so they cannot drift from the real UI. Runs against
temporary settings and a temporary log folder, so it never touches real state.
"""

from __future__ import annotations

import csv
import math
import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

# The normal Windows platform is used, so the text is drawn with real fonts.
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from netScope import appConfig  # noqa: E402

tempDir = Path(tempfile.mkdtemp(prefix="netScopeSite"))
appConfig.settingsFile = tempDir / "settings.ini"

from netScope.models.activeNetwork import ActiveNetworkInfo  # noqa: E402
from netScope.models.connectionEntry import ConnectionEntry  # noqa: E402
from netScope.models.dropout import Dropout  # noqa: E402
from netScope.models.probeResult import ProbeResult  # noqa: E402
from netScope.models.trafficSample import TrafficSample  # noqa: E402
from netScope.services import logFolderService, themeService  # noqa: E402
from netScope.services.dropoutLogService import DropoutLog  # noqa: E402
from netScope.services.measurementLogService import (  # noqa: E402
    formatTimestamp,
    measurementColumns,
    measurementFileName,
)
from netScope.ui.mainWindow import MainWindow  # noqa: E402

projectRoot = Path(__file__).resolve().parents[1]
imageDir = projectRoot / "docs" / "img"
logDir = tempDir / "Documents" / "NetScope"
network = ActiveNetworkInfo("NemoStarlink", "Wi-Fi", "192.168.1.1", True)


def pump(app: QApplication, seconds: float) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)


def saveWidget(widget, name: str) -> None:
    widget.grab().save(str(imageDir / name), "PNG")
    print(f"wrote docs/img/{name}")


def fillActivity(window: MainWindow) -> None:
    view = window.activityView
    now = datetime.now().replace(microsecond=0)
    received = sent = 0
    peakReceive = peakSend = 0.0
    for step in range(300):
        moment = now - timedelta(seconds=300 - step)
        receive = 1800 + 1200 * math.sin(step / 14) + 500 * math.sin(step / 3.1)
        send = 260 + 160 * math.sin(step / 9 + 1) + 60 * math.sin(step / 2.3)
        if 150 <= step <= 165:
            receive, send = 0.0, 0.0
        receive, send = max(0.0, receive), max(0.0, send)
        received += int(receive * 125)
        sent += int(send * 125)
        peakReceive, peakSend = max(peakReceive, receive), max(peakSend, send)
        sample = TrafficSample(
            moment, "Wi-Fi", receive, send, received, sent, peakReceive, peakSend
        )
        view.charts.addSample(sample)
    view.showStats(sample)
    view.charts.startDropout(now - timedelta(seconds=150))
    view.charts.endDropout(now - timedelta(seconds=150), now - timedelta(seconds=134))
    entries = [
            ConnectionEntry(
                "chrome.exe", "142.250.74.14", "fra16s48-in-f14.1e100.net", 443, "TCP", 6
            ),
            ConnectionEntry("ms-teams.exe", "52.114.132.46", "", 443, "TCP", 3),
            ConnectionEntry("OneDrive.exe", "13.107.136.9", "oneclient.sfx.ms", 443, "TCP", 2),
            ConnectionEntry("Spotify.exe", "35.186.224.25", "", 4070, "TCP", 1),
            ConnectionEntry("svchost.exe", "20.190.159.4", "dns.google", 53, "UDP", 2),
            ConnectionEntry("System", "192.168.1.20", "", 5353, "UDP", 1),
    ]
    view.connectionsTable.setEntries(entries)
    view.setActiveNetwork(network)


def pingRound(moment: datetime, router: float | None, cloudflare, google) -> list[ProbeResult]:
    rows = []
    for name, address, ping in (
        ("Router", "192.168.1.1", router),
        ("Cloudflare", "1.1.1.1", cloudflare),
        ("Google", "8.8.8.8", google),
    ):
        rows.append(ProbeResult(moment, name, address, ping is not None, ping))
    return rows


def fillMonitor(window: MainWindow) -> None:
    view = window.monitorView
    now = datetime.now().replace(microsecond=0)
    dropouts = []
    for step in range(300):
        moment = now - timedelta(seconds=300 - step)
        down = 120 <= step <= 126 or 230 <= step <= 233
        if step == 120 or step == 230:
            dropouts.append(moment)
        router = 2.0 + math.sin(step / 5)
        if down and step >= 231:
            router = None
        cloudflare = None if down else 21.0 + 4 * math.sin(step / 7)
        google = None if down else 24.0 + 5 * math.sin(step / 6 + 2)
        results = pingRound(moment, router, cloudflare, google)
        view.chart.addRound(results)
        view.onRoundCompleted(results)
    view.chart.startDropout(dropouts[0])
    view.chart.endDropout(dropouts[0], dropouts[0] + timedelta(seconds=7))
    view.chart.startDropout(dropouts[1])
    view.chart.endDropout(dropouts[1], dropouts[1] + timedelta(seconds=4))
    view._dropoutCount = 2
    view._showLiveStatus(pingRound(now, 2.0, 22.0, 23.0))
    view.setActiveNetwork(network)


def writeSampleDropouts() -> None:
    logDir.mkdir(parents=True, exist_ok=True)
    logFolderService.saveLogFolder(logDir)  # keep the real Documents\NetScope untouched
    log = DropoutLog(logDir)
    today = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)
    samples = [
        (today + timedelta(minutes=14, seconds=3), 5.1, 0, "NemoStarlink"),
        (today + timedelta(minutes=32, seconds=23), 12.1, 2, "NemoStarlink"),
        (today + timedelta(hours=1, minutes=4, seconds=42), 4.0, 1, "NemoStarlink"),
        (today + timedelta(hours=8, minutes=25, seconds=59), 2.0, 1, "homeFrancois"),
        (today + timedelta(hours=8, minutes=41, seconds=21), 7.1, 0, "homeFrancois"),
    ]
    for start, seconds, routerOk, name in samples:
        log.writeDropout(Dropout(start, networkName=name))
        end = start + timedelta(seconds=seconds)
        log.writeDropout(Dropout(start, end, 4, routerOk, 2, networkName=name))


def sampleDayRows(day: datetime, steps: int, downRanges, seed: float):
    """Made-up ping rows that end at the given moment, one test round every 10 seconds."""
    rows = []
    start = day.replace(microsecond=0) - timedelta(seconds=10 * steps)
    for step in range(steps):
        moment = start + timedelta(seconds=10 * step)
        down = any(a <= step <= b for a, b in downRanges)
        router = 2.0 + math.sin(step / 5 + seed)
        cloudflare = 21.0 + 4 * math.sin(step / 7 + seed)
        google = 24.0 + 5 * math.sin(step / 6 + seed + 2)
        for name, address, ping in (
            ("Router", "192.168.1.1", router),
            ("Cloudflare", "1.1.1.1", None if down else cloudflare),
            ("Google", "8.8.8.8", None if down else google),
        ):
            if ping is None:
                rows.append([formatTimestamp(moment), name, address, "Failed", "", "Timed out"])
            else:
                rows.append([formatTimestamp(moment), name, address, "OK", f"{ping:.1f}", ""])
    return rows


def writeSampleDailyLogs() -> None:
    """Three daily log files for Logs Review, plus two dropouts on the newest day."""
    logDir.mkdir(parents=True, exist_ok=True)
    today = datetime.now().replace(microsecond=0)
    # Yesterday ends at midnight and today starts there, so both files together look continuous.
    midnight = today.replace(hour=0, minute=0, second=0, microsecond=0)
    days = [
        (midnight + timedelta(minutes=40), 240, [(120, 125)], 0.0),
        (midnight, 240, [(60, 63)], 1.5),
        (midnight - timedelta(days=2) + timedelta(hours=15), 240, [], 3.0),
    ]
    for end, steps, downs, seed in days:
        # The file that ends at midnight belongs to the day before.
        day = (end - timedelta(seconds=1)).date()
        path = logDir / measurementFileName(day)
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(measurementColumns)
            writer.writerows(sampleDayRows(end, steps, downs, seed))
    log = DropoutLog(logDir)
    midnight = today.replace(hour=0, minute=0, second=0, microsecond=0)
    for begin, seconds, routerOk in (
        (midnight - timedelta(minutes=30), 40, 0),
        (midnight + timedelta(minutes=20), 60, 3),
    ):
        log.writeDropout(Dropout(begin, networkName="NemoStarlink"))
        end = begin + timedelta(seconds=seconds)
        log.writeDropout(Dropout(begin, end, 4, routerOk, 2, networkName="NemoStarlink"))


def fillLogsReview(app: QApplication, window: MainWindow) -> None:
    view = window.logsReviewView
    window.mainTabs.setCurrentWidget(view)
    pump(app, 0.5)
    view.fileList.item(1).setCheckState(Qt.CheckState.Checked)  # also graph yesterday
    deadline = time.time() + 5
    while time.time() < deadline and view._worker is not None:
        pump(app, 0.1)
    pump(app, 1.0)
    print("Logs Review summary:", view.summaryLabel.text())


def main() -> int:
    imageDir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(appConfig.resourcesDir / "netScope.png", imageDir / "icon.png")
    print("wrote docs/img/icon.png")
    writeSampleDropouts()
    # The Dropouts window reads this folder; the Settings dialog still shows the default.

    app = QApplication(sys.argv)
    themeService.applyTheme(themeService.lightTheme)
    window = MainWindow()
    window.resize(1000, 720)
    window.move(-4000, -4000)  # off the screen, so nothing flashes on the desktop
    window.show()
    pump(app, 0.5)

    fillActivity(window)
    window.mainTabs.setCurrentWidget(window.activityView)
    pump(app, 0.5)
    saveWidget(window, "activityTab.png")

    fillMonitor(window)
    window.mainTabs.setCurrentWidget(window.monitorView)
    pump(app, 0.5)
    saveWidget(window, "dropoutsTab.png")

    window.monitorView.onDropoutsClicked()
    pump(app, 0.5)
    dialog = window.monitorView.dropoutsDialog
    dialog._folderProvider = lambda: logDir
    dialog.refresh()
    dialog.resize(920, 440)
    dialog.move(-4000, -4000)
    pump(app, 0.3)
    saveWidget(dialog, "dropoutsWindow.png")
    dialog.close()

    # Logs Review gets its own sample daily files, after the Dropouts window picture.
    writeSampleDailyLogs()
    fillLogsReview(app, window)
    saveWidget(window, "logsReviewTab.png")

    from netScope.ui.settings.settingsDialog import SettingsDialog

    logFolderService.saveLogFolder(None)  # the Settings picture shows the default folder

    settings = SettingsDialog(window)
    settings.move(-4000, -4000)
    settings.show()
    pump(app, 0.3)
    settings.adjustSize()
    pump(app, 0.2)
    saveWidget(settings, "settingsDialog.png")
    settings.close()

    window.close()
    shutil.rmtree(tempDir, ignore_errors=True)
    print("Temporary settings and logs removed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

