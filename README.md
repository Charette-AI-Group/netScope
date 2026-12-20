# NetScope – PC Network Activity Monitor

**[NetScope website and user manual](https://charette-ai-group.github.io/netScope/)** — the full manual lives on the website, published from `docs/`.

NetScope – PC Network Activity Monitor desktop app (PySide6)

## What it does

NetScope has three tabs:

**Activity Monitoring** (live only, no log files):

- Shows live **Receiving** and **Sending** charts of a network adapter, in Kbps, for the last
  5 minutes. **Adapter**: **Auto** or one chosen adapter.
- Shows light red bands on both charts where the internet was down, when Dropouts Monitoring
  is also running.
- **Active Connections** table: which programs are connected to which computers
  (Program, Destination, Port, Protocol, Count). Works without Administrator rights.
- **Detailed Speeds (Admin)**: after Windows asks for Administrator permission, adds live
  Receiving and Sending speeds for each connection.

**Dropouts Monitoring**:

- Tests the connection every second (ping to your router, Cloudflare 1.1.1.1 and Google 8.8.8.8).
- Shows a live chart of the last 5 minutes, with red bands for internet dropouts.
- Saves every test to a daily CSV file and each dropout to `netScope-dropouts.csv`
  (default folder: `Documents\NetScope`).
- **Dropouts** window: the history of dropouts, with Today / Last 7 Days / All Time filters.

**Logs Review**:

- Lists the saved daily CSV log files (`netScope-YYYY-MM-DD.csv`), newest first. Check one or
  more files to graph them together on the same time axis, or use **Open Files...** to add
  CSV log files from another folder.
- The summary line shows how many files, tests and dropouts are loaded, and the average ping
  for each target.
- Dropouts saved in `netScope-dropouts.csv` during the loaded time show as light red bands.

**Zoom and pan** (on all three tabs):

- The zoom buttons are on the right of the top button row: **Reset Zoom**, **Zoom In**
  (on by default), **Zoom Out** and **Pan**.
- With **Zoom In**, drag across a part of the chart to zoom into that time. **Zoom Out** shows
  1.5 times more time. With **Pan**, drag the chart sideways to move along the time axis.
  The mouse wheel also zooms the time axis.
- Zoom and pan only change the time axis. The left axis fits the curves you see.
- While a chart is zoomed, its background has a light green tint and **Reset Zoom** turns
  green. Click **Reset Zoom** or double-click the chart to see the full time again.

**Activity Monitoring and Dropouts Monitoring**:

- Show which network the PC is using, for example
  `Network: Wi-Fi — NemoStarlink (Router: 192.168.1.1)`, updated automatically.
- **Settings** menu: test interval, log folder, chart time window, and how many days of daily
  files to keep.

See `docs/manual/README.md` (**Help > User Manual**) for how to use it.

## One-time setup

```powershell
cd W:\projects\26netScope
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

## Daily workflow

```powershell
cd W:\projects\26netScope
.\.venv\Scripts\Activate.ps1
net-scope
```

Or without the script entry point:

```powershell
python -m netScope.main
```

Or just double-click **`runApp.cmd`** in the project folder (needs the one-time setup done first).

## App icon

The icon is generated, not hand-drawn: `tools/makeIcon.py` draws it with Qt at every size
(16 to 256 px) and writes `src/netScope/resources/netScope.ico` and `netScope.png`.
Edit that script and re-run it to change the artwork:

```powershell
.\.venv\Scripts\python.exe tools\makeIcon.py
```

## Tests and lint

```powershell
pytest
ruff check src tests tools
```

## Structure

| Layer | Folder | Purpose |
|-------|--------|---------|
| Entry | `src/netScope/main.py` | Start `QApplication`, show main window |
| Config | `src/netScope/appConfig.py` | Paths, defaults, app metadata |
| UI | `src/netScope/ui/` | Widgets and dialogs only |
| Services | `src/netScope/services/` | Business logic (no Qt widgets) |
| Models | `src/netScope/models/` | Plain Python data types |

Main parts:

| Part | Files |
|------|-------|
| Pings and router address | `services/pingService.py`, `gatewayService.py`, `probeRoundService.py` |
| Dropout rule | `services/dropoutDetector.py` |
| Log files | `services/connectionLogger.py`, `measurementLogService.py`, `dropoutLogService.py`, `csvAppender.py`, `logRetentionService.py`, `logFolderService.py` |
| Background thread | `services/monitorWorker.py` |
| Dropout history | `services/dropoutHistoryService.py` |
| Settings | `services/probeIntervalService.py`, `logFolderService.py`, `logRetentionService.py` |
| Dropouts Monitoring screen and chart | `ui/monitor/monitorView.py`, `ui/monitor/liveChartWidget.py` |
| Logs Review tab and chart | `ui/logsReview/logsReviewView.py`, `ui/logsReview/logsChartWidget.py`, `services/logsReview/` |
| Chart zoom and pan | `ui/widgets/chartZoomBar.py` |
| Dropouts window | `ui/dropouts/dropoutsDialog.py` |
| Settings window | `ui/settings/settingsDialog.py` |
| Activity Monitoring | `services/activity/` (traffic, connections, detailed speeds), `ui/activity/` |
| Current network | `services/activeNetworkService.py`, `services/activeNetworkWorker.py` |

See `AGENTS.md` for architecture and naming conventions (for you and AI agents).

---
*Created from the Qt App Template.*
