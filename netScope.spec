# PyInstaller build configuration for NetScope - Windows only.
#
#     python -m PyInstaller netScope.spec --noconfirm
#         -> dist/NetScope.exe (one file, the portable copy)
#
# With NETSCOPE_ONEDIR=1 in the environment it builds a folder bundle:
#
#         -> dist/NetScope/NetScope.exe
#
# That is what the Windows installer packages (tools/buildInstaller.py). A
# one-file build unpacks itself to a temp folder on every launch, which is a
# fair price for a download you hand somebody, and the wrong one for an
# application they installed.
#
# NetScope uses Windows-only APIs (IcmpSendEcho, GetBestRoute, the Windows
# Network List Manager, Windows ETW), so there is no macOS or Linux build.
#
# The same NetScope.exe is also the hidden "Detailed Speeds (Admin)" helper:
# NetScope starts it again with --etw-helper (see main.py).

import os

# Pillow (build extra) is not needed: the .ico is already in the repository.
appIcon = "src/netScope/resources/netScope.ico"

oneDir = os.environ.get("NETSCOPE_ONEDIR") == "1"

# pyqtgraph picks its Qt binding at import time; make sure PySide6 is bundled.
# pyqtgraph imports PySide6.QtOpenGL and QtOpenGLWidgets, so those must NOT be excluded.
hiddenImports = ["pyqtgraph", "numpy", "psutil"]

# Qt ships far more than this app uses.
excludedModules = [
    "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D",
    "PySide6.QtQuickWidgets", "PySide6.Qt3DCore", "PySide6.Qt3DRender",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets", "PySide6.QtWebChannel", "PySide6.QtSql",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtSerialPort", "PySide6.QtBluetooth", "PySide6.QtPositioning",
    "PySide6.QtSensors", "PySide6.QtDesigner", "PySide6.QtHelp",
    "PySide6.QtUiTools", "PySide6.QtSvgWidgets",
    "PyQt5", "PyQt6", "PySide2",
    "tkinter", "unittest", "doctest",
]

a = Analysis(
    ["src/netScope/main.py"],
    pathex=["src"],
    binaries=[],
    datas=[
        ("src/netScope/resources", "resources"),
        ("docs/manual", "docs/manual"),
    ],
    hiddenimports=hiddenImports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludedModules,
    noarchive=False,
)

pyz = PYZ(a.pure)

exeArguments = {
    "name": "NetScope",
    "debug": False,
    "bootloader_ignore_signals": False,
    "strip": False,
    "upx": False,
    "upx_exclude": [],
    "console": False,
    "icon": appIcon,
    "disable_windowed_traceback": False,
    "argv_emulation": False,
    "target_arch": None,
    "codesign_identity": None,
    "entitlements_file": None,
}

if oneDir:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **exeArguments)
    bundleTarget = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name="NetScope",
    )
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], runtime_tmpdir=None, **exeArguments)
    bundleTarget = exe
