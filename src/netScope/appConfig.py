"""Application configuration — paths, defaults, and metadata."""

from __future__ import annotations

import os
import sys
from pathlib import Path

appName = "NetScope – PC Network Activity Monitor"
appVersion = "0.6.0"
organizationName = "Charette-AI-Group"
windowsAppUserModelId = "CharetteAIGroup.NetScope"

# Help > About contents
editorName = "Francois Charette, PhD"
aiAgentName = "Grok"
copyrightHolder = "Charette AI Group, LLC"
# createNewApp rewrites the package name throughout, so this follows the repo
# it actually creates without anyone having to remember to edit it.
repoUrl = "https://github.com/Charette-AI-Group/netScope"

# Donate button, shared across the Charette AI Group applications so they look
# like they come from the same place.
donateUrl = "https://www.paypal.com/donate/?hosted_button_id=FEM4WLD7LHY36"
donateColour = "#f0b232"
donateTextColour = "#1f1e1b"
donatePressedColour = "#d9991f"

projectRoot = Path(__file__).resolve().parents[2]
if getattr(sys, "frozen", False):
    # A PyInstaller build unpacks its bundled files into sys._MEIPASS.
    bundleDir = Path(getattr(sys, "_MEIPASS", projectRoot))
    resourcesDir = bundleDir / "resources"
else:
    bundleDir = projectRoot
    resourcesDir = Path(__file__).resolve().parent / "resources"
# The app icon; both files are produced by tools/makeIcon.py (macOS has no use for .ico).
iconFile = resourcesDir / ("netScope.png" if sys.platform == "darwin" else "netScope.ico")
# Set this to 1 to start straight into the window, with no splash screen.
noSplashEnvVar = "NETSCOPE_NO_SPLASH"

# Help > User Manual. The copy in the checkout is what a new app has, and it is
# enough: the menu item works from the first run rather than being a promise.
manualPath = bundleDir / "docs" / "manual" / "README.md"
# Publishing is opt-in. Set this once the manual is pushed somewhere that
# renders markdown - GitHub shows screenshots that a local .md opened in an
# editor does not - and the published copy becomes the preferred one, with the
# local copy as the offline fallback. Left empty it stays local and no network
# request is made at all, which is the honest default: a new app has nothing
# published yet, and deriving a URL from repoUrl would hand most apps an
# address that 404s and a wait to discover it.
#     manualUrl = f"{repoUrl}/blob/main/docs/manual/README.md"
manualUrl = "https://charette-ai-group.github.io/netScope/"
# How long to wait for the published copy before falling back to the local one.
manualTimeoutSeconds = 3.0

appDataDir = Path(os.environ.get("APPDATA", str(Path.home()))) / appName
settingsFile = appDataDir / "settings.ini"
windowTitle = appName
defaultWindowWidth = 800
defaultWindowHeight = 600

# Connection tests (ping). A test that gets no answer within this time counts as failed.
pingTimeoutMs = 1000
# Special address meaning "find the router's address by itself".
routerAutoAddress = "auto"
# To find the router, Windows is asked which way it would send traffic to this address.
gatewayProbeAddress = "1.1.1.1"
# What is tested in each round: (name shown to the user, address or host name).
defaultProbeTargets: tuple[tuple[str, str], ...] = (
    ("Router", routerAutoAddress),
    ("Cloudflare", "1.1.1.1"),
    ("Google", "8.8.8.8"),
)

# Log files. Default folder = the user's Documents folder + this subfolder.
logSubfolderName = "NetScope"
# Daily measurement files are named like netScope-2026-12-17.csv.
logFilePrefix = "netScope"
dropoutsLogFileName = "netScope-dropouts.csv"
# Dropout rule: the internet is down in a round when all of these targets fail,
# and a dropout starts after this many down rounds in a row.
routerTargetName = "Router"
internetTargetNames: tuple[str, ...] = ("Cloudflare", "Google")
dropoutFailedRoundsToStart = 2
# Daily measurement files older than this many days are deleted (0 = keep forever).
defaultLogRetentionDays = 30

# Live monitoring. How often to test (seconds), within the allowed range; the Settings menu
# (a later step) changes the saved value.
defaultProbeIntervalSeconds = 1.0
minProbeIntervalSeconds = 0.5
maxProbeIntervalSeconds = 60.0
# The live chart shows this many seconds (5 minutes) and keeps twice that in memory.
liveChartWindowSeconds = 300
liveChartKeepSeconds = 600
# The chart's height is at least this many ms, so tiny pings do not look huge.
liveChartMinTopMs = 50
# On closing the window, wait up to this long for the monitor thread (a ping can take 1 s).
workerStopWaitMs = 10000

# Activity Monitoring: which adapter to watch. "auto" = choose it by itself.
defaultActivityAdapter = "auto"
# How often the traffic is measured, and how much time the charts show (5 minutes),
# keeping twice that in memory.
activityPollIntervalSeconds = 1.0
activityChartWindowSeconds = 300
activityChartKeepSeconds = 600
# How often the list of active connections is refreshed.
activityConnectionsPollSeconds = 2.0

# Detailed Speeds (Admin / Windows ETW) helper settings.
etwSessionName = "NetScopeTrafficTrace"
detailedSpeedsIntervalSeconds = 1.0
detailedSpeedsConnectTimeoutSeconds = 30.0
