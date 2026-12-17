# NetScope – PC Network Activity Monitor

NetScope – PC Network Activity Monitor desktop app (PySide6)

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

## Tests and lint

```powershell
pytest
ruff check src tests
```

## Structure

| Layer | Folder | Purpose |
|-------|--------|---------|
| Entry | `src/netScope/main.py` | Start `QApplication`, show main window |
| Config | `src/netScope/appConfig.py` | Paths, defaults, app metadata |
| UI | `src/netScope/ui/` | Widgets and dialogs only |
| Services | `src/netScope/services/` | Business logic (no Qt widgets) |
| Models | `src/netScope/models/` | Plain Python data types |

See `AGENTS.md` for architecture and naming conventions (for you and AI agents).

---
*Created from the Qt App Template.*
