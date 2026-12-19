"""Tests for starting the Detailed Speeds helper, and for the frozen .exe entry points."""

from __future__ import annotations

import sys
from pathlib import Path

from netScope import appConfig
from netScope import main as mainModule
from netScope.services.activity import detailedSpeedsService, etwHelperMain


def testHelperArgumentsFromPythonUseTheScript(monkeypatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    args = detailedSpeedsService.buildHelperArguments(5000, "abc", 42)
    assert args[0].endswith("etwHelperMain.py")
    assert "--src-dir" in args
    assert "--etw-helper" not in args
    assert args[args.index("--port") + 1] == "5000"
    assert args[args.index("--token") + 1] == "abc"
    assert args[args.index("--parent-pid") + 1] == "42"


def testHelperArgumentsFromTheExeUseEtwHelper(monkeypatch) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    args = detailedSpeedsService.buildHelperArguments(5000, "abc", 42)
    assert args[0] == "--etw-helper"
    assert not any(arg.endswith(".py") for arg in args)
    assert "--src-dir" not in args
    assert args[args.index("--port") + 1] == "5000"
    assert args[args.index("--parent-pid") + 1] == "42"
    # The helper itself accepts exactly these arguments.
    parsed = etwHelperMain.parseArgs(args[1:])
    assert (parsed.port, parsed.token, parsed.parentPid) == (5000, "abc", 42)


def testMainHandsEtwHelperArgumentsToTheHelper(monkeypatch) -> None:
    seen: list[list[str]] = []

    def fakeHelper(arguments: list[str]) -> int:
        seen.append(arguments)
        return 7

    monkeypatch.setattr(mainModule, "runHelper", fakeHelper)
    monkeypatch.setattr(
        sys, "argv", ["NetScope.exe", "--etw-helper", "--port", "5000", "--token", "abc"]
    )
    monkeypatch.setattr(
        mainModule, "QApplication", lambda *a: (_ for _ in ()).throw(AssertionError("Qt started"))
    )
    assert mainModule.main() == 7
    assert seen == [["--port", "5000", "--token", "abc"]]


def testSelfTestReportsIconAndManual(tmp_path: Path, monkeypatch) -> None:
    report = tmp_path / "selftest.txt"
    monkeypatch.setattr(sys, "argv", ["NetScope.exe", "--selftest", str(report)])
    assert mainModule.main() == 0
    text = report.read_text(encoding="utf-8")
    assert f"version={appConfig.appVersion}" in text
    assert "iconFound=True" in text
    assert "manualFound=True" in text


def testSourcePathsPointAtTheProject() -> None:
    assert appConfig.iconFile.is_file()
    assert appConfig.manualPath.is_file()
    assert appConfig.manualPath.name == "README.md"
