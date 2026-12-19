"""Which network adapter Activity Monitoring watches, remembered in the settings.

"auto" means: choose the active adapter by itself.
"""

from __future__ import annotations

from netScope import appConfig
from netScope.services import settingsService

adapterKey = "activity/adapter"


def loadAdapter() -> str:
    """The saved adapter name, or "auto" when none is saved."""
    value = settingsService.openSettings().value(adapterKey, appConfig.defaultActivityAdapter)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return appConfig.defaultActivityAdapter


def saveAdapter(adapterName: str | None) -> None:
    """Remember an adapter. None, "" or "auto" goes back to choosing it by itself."""
    name = (adapterName or "").strip()
    settingsService.writeValue(adapterKey, "" if name in ("", "auto") else name)
