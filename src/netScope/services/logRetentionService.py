"""Delete old daily measurement files, so the log folder does not grow forever.

Only files named exactly like netScope-2026-12-17.csv are ever deleted. The
dropouts file (netScope-dropouts.csv) and any other file are never touched.
How many days to keep is saved in the app settings; 0 means keep forever.
"""

from __future__ import annotations

import logging
import re
from datetime import date, timedelta
from pathlib import Path

from netScope import appConfig
from netScope.services import settingsService

logger = logging.getLogger(__name__)

retentionDaysKey = "logging/retentionDays"
keepForever = 0

_dailyFilePattern = re.compile(
    rf"^{re.escape(appConfig.logFilePrefix)}-(\d{{4}}-\d{{2}}-\d{{2}})\.csv$"
)


def loadRetentionDays() -> int:
    """Days of daily files to keep (0 = keep forever). Bad or missing value -> the default."""
    value = settingsService.openSettings().value(
        retentionDaysKey, appConfig.defaultLogRetentionDays
    )
    try:
        days = int(value)
    except TypeError, ValueError:
        return appConfig.defaultLogRetentionDays
    return days if days >= 0 else appConfig.defaultLogRetentionDays


def saveRetentionDays(days: int) -> None:
    """Remember how many days to keep (0 = keep forever)."""
    settingsService.writeValue(retentionDaysKey, max(0, int(days)))


def dailyFileDate(path: Path) -> date | None:
    """The day in a daily file name like netScope-2026-12-17.csv, or None for any other file."""
    match = _dailyFilePattern.match(path.name)
    if match is None:
        return None
    try:
        return date.fromisoformat(match.group(1))
    except ValueError:
        return None


def deleteOldLogFiles(folder: Path, retentionDays: int, today: date | None = None) -> list[Path]:
    """Delete daily files strictly older than retentionDays days before today.

    With 30 days on 2026-12-17, files up to 2026-11-16 are deleted and
    2026-11-17 is kept. Returns the files deleted. Never raises: a locked or
    missing file is logged and skipped.
    """
    if retentionDays <= keepForever:
        return []
    cutoff = (today or date.today()) - timedelta(days=retentionDays)
    try:
        candidates = [path for path in Path(folder).iterdir() if path.is_file()]
    except OSError as error:
        logger.debug("Cannot list log folder %s: %s", folder, error)
        return []
    deleted: list[Path] = []
    for path in sorted(candidates):
        fileDate = dailyFileDate(path)
        if fileDate is None or fileDate >= cutoff:
            continue
        try:
            path.unlink()
        except FileNotFoundError:
            continue  # already gone - nothing to do
        except OSError as error:
            logger.warning("Could not delete old log file %s: %s", path, error)
            continue
        deleted.append(path)
    if deleted:
        logger.info("Deleted %s old log file(s) from %s", len(deleted), folder)
    return deleted
