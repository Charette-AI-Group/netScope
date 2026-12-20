# NetScope – User Manual

NetScope watches your PC's network. It has three tabs at the top of the window:

- **Activity Monitoring** shows how much data goes in and out of your PC, live.
- **Dropouts Monitoring** tests your internet connection and records when the internet
  stops working (a **dropout**).
- **Logs Review** lets you open one or more saved daily log files and graph them together.

Activity Monitoring and Dropouts Monitoring show which network your PC is using right now (see **Which network is used**).

## Which network is used

NetScope shows the network your PC is using, so you can see it at a glance without opening
a log file. For example:

`Network: Wi-Fi — NemoStarlink (Router: 192.168.1.1)`

- On the **Dropouts Monitoring** tab, it is shown in **bold**, centered on its own line under the buttons.
- On the **Activity Monitoring** tab, it is shown at the start of the line with the numbers.
- It updates by itself every couple of seconds, also before you click Start. When you switch
  to another network, the text changes by itself.
- If the PC is not connected, it shows `Network: Offline`.

## Activity Monitoring

This tab shows live information only. It does **not** write any log files.

### Start and stop

- The **Activity Monitoring** tab is the first tab when NetScope opens.
- Click **Start Monitoring**. The button turns green and its text changes to
  **Stop Monitoring**.
- Click **Stop Monitoring** to stop. The charts stop moving, and the connection list keeps
  its last content so you can still read it.

### Adapter and the numbers

- **Adapter:** choose **Auto** or one network adapter (for example **Wi-Fi**). **Auto** lets
  NetScope choose the adapter that carries the internet traffic. Your choice is remembered.
- The line under the buttons shows the current network, the adapter, and the speed:
  - **Receiving** and **Sending**: the current speed in **Kbps** (kilobits per second).
  - **Peak**: the highest speed since you clicked **Start Monitoring**.
  - **Total**: all data received or sent since you clicked **Start Monitoring**.

### The live charts

- Two charts: **Receiving** on top (teal) and **Sending** below (orange).
- The charts show the **last 5 minutes** by default and move forward by themselves.
  You can change this in Settings (**Chart time window (minutes)**).
- When **Dropouts Monitoring** is also running, a **light red band** appears on both charts
  where the internet was down, the same as on the Dropouts chart.

### Active Connections

Below the charts, the **Active Connections** table lists which programs are connected to
other computers right now. It works without Administrator rights.

| Column | What it shows |
|--------|---------------|
| **Program** | The program that opened the connection |
| **Destination** | The other computer: its name and address, like `dns.google (8.8.8.8)`, or only the address when the name is not known |
| **Port** | The port number on the other computer, for example 443 |
| **Protocol** | **TCP** or **UDP** |
| **Count** | How many connections of the same kind are open |

- The list is refreshed every 2 seconds.
- Some connections belong to Windows and cannot be named without Administrator rights.
  They are shown as **System** or **Unknown**.
- Drag the line between the charts and the table to give more room to one or the other.

### Detailed Speeds (Admin)

The **Detailed Speeds (Admin)** button adds the speed of each connection to the table.

- Click **Detailed Speeds (Admin)**. If monitoring is not running, it starts by itself.
- Windows asks for Administrator permission. NetScope stays open; it does not restart.
- After you allow it, a small hidden helper measures the traffic of each connection.
- The table then also shows **Receiving** and **Sending** in Kbps for each connection, and
  the busiest connections are at the top.
- If you click **No** on the Windows question, NetScope simply stays in the normal mode.
- Click **Stop Detailed Speeds** to go back to the normal table. **Stop Monitoring** and
  closing the window also stop the helper.

## Dropouts Monitoring

### Start and stop

- Open the **Dropouts Monitoring** tab.
- Click **Start Logging**. The button turns green and its text changes to **Stop Logging**.
- Click **Stop Logging** to stop. If a dropout is still going on, NetScope closes it in the
  log with the note "App stopped during dropout".
- Closing the window also stops logging cleanly.

The status bar at the bottom shows what is happening right now:

- `Online — Router: 2 ms, Cloudflare: 22 ms, Google: 21 ms | Dropouts: 0`
- `Offline (4 s) | Dropouts: 1` (no internet for 4 seconds)
- `Stopped` (not logging)

"Dropouts" here counts the dropouts since you clicked **Start Logging**.

### What is tested

Each test round sends a small "ping" (an "are you there?" message) to three places at the
same time:

| Name | What it is |
|------|------------|
| **Router** | Your own router (box) at home. NetScope finds its address by itself. |
| **Cloudflare** | A large internet service, address 1.1.1.1 |
| **Google** | A large internet service, address 8.8.8.8 |

The time for the answer is shown in **ms** (milliseconds, 1000 ms = 1 second). Smaller is better.

### The live chart

- One line for each target: **green** = Router, **orange** = Cloudflare, **blue** = Google.
- The chart shows the **last 5 minutes** by default and moves forward by itself.
  You can change this in Settings (**Chart time window (minutes)**).
- The left side is the ping time in ms. The bottom shows the clock time.
- A **gap** in a line means that target did not answer (the ping failed).
- A **light red band** shows a dropout. It grows while the dropout is going on and stops
  where the internet came back.

### What counts as a dropout

- The internet is **down** in a round when **both** Cloudflare and Google do not answer.
- A dropout **starts** after **2 down rounds in a row**. One lost ping alone is not a dropout.
- The dropout start time is the time of the first of those down rounds.
- The dropout **ends** at the first round where Cloudflare or Google answers again.

### The Dropouts window

Click the **Dropouts** button to open it. You can keep it open while NetScope runs: it
updates by itself when a dropout starts or ends.

- **Show:** choose **Today**, **Last 7 Days** or **All Time**.
- The line at the top gives the totals, for example:
  `2 dropouts — Total offline: 1 min 16 s (Router answered: 1, Router down: 1)`
- The table shows each dropout, newest at the top: **Start Time**, **End Time**,
  **Duration**, **Network**, **Router Answering** and **Note**.
- **Network** is the network in use just before the dropout, for example
  **NemoStarlink** or **Ethernet**. It is empty for dropouts saved by an older
  version of NetScope.
- **Refresh** reads the file again. **Close** closes the window.

**Router Answering** tells you where the problem probably was:

| Value | Meaning |
|-------|---------|
| **Yes** | The router answered the whole time. The problem was **after** the router: the internet side (for example Starlink). |
| **No** | The router did not answer. The problem was on **your side**: the PC, Wi-Fi or cable. |
| **Partly** | Some of each. |

A dropout with no End Time has the note **In progress** (it is still going on) or
**No end recorded** (NetScope or the PC stopped before the internet came back).

### The log files

Click **Open Log Folder** to see them in File Explorer. By default they are in
**Documents\\NetScope**. All files open in Excel.

| File | What is inside |
|------|----------------|
| `netScope-YYYY-MM-DD.csv` (one per day, for example `netScope-2026-12-17.csv`) | Every test: Date Time, Target, Address, Status (OK or Failed), Ping (ms), Error |
| `netScope-dropouts.csv` (one file for all days) | One **Started** row when a dropout starts and one **Ended** row when it ends: Event, Start Time, End Time, Duration (s), Router Answering, Note, Network |

- A new daily file starts by itself after midnight.
- Rows are saved right away, so nothing is lost if NetScope or the PC stops.
- If a file is open in Excel, Excel locks it. NetScope keeps the new rows and writes them as
  soon as the file is free.
- Old daily files are deleted after the number of days set in Settings (30 days by default).
  The dropouts file is **never** deleted.
- Only **Dropouts Monitoring** writes log files. **Activity Monitoring** does not.

## Logs Review

The **Logs Review** tab lets you look back at saved daily log files (`netScope-YYYY-MM-DD.csv`)
without opening Excel.

- The list on the left shows all daily log files in your log folder, newest at the top.
  Each file is shown by its date, for example `2026-12-19`. When you first open the tab,
  the newest file is checked and graphed automatically.
- Check one or more files to graph them together on the same time axis.
- **Open Files...** lets you add CSV log files from any other folder.
- **Refresh** reloads the file list from your log folder. **Select All** checks every file
  in the list; **Clear** unchecks all of them.
- The line above the chart shows how many files, tests (ping rows) and dropouts are loaded,
  along with the average ping for each target, for example:
  `2 files · 3,600 tests · 2 dropouts · Router 2.0 ms · Cloudflare 21.0 ms · Google 24.0 ms`.
- Any dropouts recorded in `netScope-dropouts.csv` during the loaded time appear as light
  red bands on the chart, just like on the live tabs.
- The curves use the same colours as the Dropouts chart: **green** = Router,
  **orange** = Cloudflare, **blue** = Google. A gap in a line means that target did not answer.
- Use **Zoom In**, **Zoom Out**, **Pan** and **Reset Zoom** on the top right (or double-click
  the chart) to inspect any part of the curves. **Reset Zoom** shows the full time span of
  the loaded files again.

## Zoom and pan the charts

The charts on all three tabs have the same small bar of controls, on the right side of the
top button row. On the **Activity Monitoring** tab, one bar controls the **Receiving** and
**Sending** charts together.

From left to right, the bar has:

- **Reset Zoom**: shows the full current time window again and follows the live data again.
  You can also **double-click** the chart to do the same. Changing **Chart time window
  (minutes)** in Settings also goes back to the live view.
- **Zoom In** is on by default, and its button is blue. Drag across a part of the chart to
  choose a time span. The chart zooms into that time.
- **Zoom Out**: shows 1.5 times more time around the middle of the view, up to the time kept
  by the chart.
- **Pan**: drag the chart sideways with the left mouse button to move along the time axis.
  The **Pan** button turns blue while it is on. The mouse wheel zooms the time axis in or out
  around the mouse pointer, whichever tool is on.

Zoom, pan and the mouse wheel only change the time (bottom axis). The left axis always
fits the curves in the time you see, starting at 0.

When you zoom or move the view, the chart stops following the live data, but new points
and dropout bands are still drawn. While a chart is zoomed, its background changes colour
(a light green tint in the light theme, a dark green tint in the dark theme) and **Reset Zoom**
turns green. After **Reset Zoom**, the background is normal again.

On the **Activity Monitoring** tab, zooming or moving one chart sideways also moves the
other chart, so both always show the same time.

## Settings

Open **Settings > Settings...** (or press **Ctrl+,**).

| Setting | What it does |
|---------|--------------|
| **Test every (seconds)** | How often the connection is tested: from 0.5 to 60 seconds. Default: 1 second. |
| **Log folder** | Where the log files are saved. **Browse...** lets you choose a folder. **Use Default** goes back to Documents\\NetScope. |
| **Keep daily log files (days)** | Daily files older than this are deleted. **0 = Keep forever**. Default: 30 days. The dropouts file is never deleted. |
| **Chart time window (minutes)** | How many minutes the live charts on both tabs show: from 1 to 120 minutes. Default: 5 minutes. The charts change right away when you click **Save**. |

Click **Save** to keep the changes, or **Cancel** to forget them. Saved changes are used right
away, even while logging is running: the next test round uses the new values. NetScope checks
that the log folder can be created before saving.

## Theme

**Help > Theme** chooses light, dark, or the same as Windows.
