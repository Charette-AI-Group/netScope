"""Tests for deleting old daily log files."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from netScope import appConfig
from netScope.services import logRetentionService, settingsService
from netScope.services.logRetentionService import dailyFileDate, deleteOldLogFiles

today = date(2026, 12, 17)


def makeFiles(folder: Path, *names: str) -> list[Path]:
    paths = [folder / name for name in names]
    for path in paths:
        path.write_text("x")
    return paths


def testFilesStrictlyOlderThanTheRetentionAreDeleted(tmp_path) -> None:
    tooOld, lastKept, recent, todays = makeFiles(
        tmp_path,
        "netScope-2026-11-16.csv",
        "netScope-2026-11-17.csv",
        "netScope-2026-12-01.csv",
        "netScope-2026-12-17.csv",
    )

    deleted = deleteOldLogFiles(tmp_path, 30, today)

    assert deleted == [tooOld]
    assert not tooOld.exists()
    assert lastKept.exists() and recent.exists() and todays.exists()


def testZeroMeansKeepForever(tmp_path) -> None:
    (ancient,) = makeFiles(tmp_path, "netScope-2001-01-01.csv")

    assert deleteOldLogFiles(tmp_path, 0, today) == []
    assert ancient.exists()


def testTheDropoutsFileAndOtherFilesAreNeverTouched(tmp_path) -> None:
    others = makeFiles(
        tmp_path,
        "netScope-dropouts.csv",
        "notes.txt",
        "other-2001-01-01.csv",
        "netScope-2001-01-01.csv.bak",
        "netScope-2001-13-45.csv",
        "my netScope-2001-01-01.csv",
    )
    (tmp_path / "netScope-2001-01-02.csv").mkdir()  # a folder, not a file

    assert deleteOldLogFiles(tmp_path, 1, today) == []
    assert all(path.exists() for path in others)
    assert (tmp_path / "netScope-2001-01-02.csv").is_dir()


def testALockedFileIsSkippedAndTheRestAreStillDeleted(tmp_path, monkeypatch) -> None:
    locked, other = makeFiles(tmp_path, "netScope-2026-01-01.csv", "netScope-2026-01-02.csv")
    realUnlink = Path.unlink

    def fakeUnlink(self: Path, missing_ok: bool = False) -> None:
        if self.name == locked.name:
            raise PermissionError("file is open in Excel")
        realUnlink(self)

    monkeypatch.setattr(Path, "unlink", fakeUnlink)

    assert deleteOldLogFiles(tmp_path, 30, today) == [other]
    assert locked.exists()


def testAFileThatVanishesIsFine(tmp_path, monkeypatch) -> None:
    makeFiles(tmp_path, "netScope-2026-01-01.csv")

    def goneUnlink(self: Path, missing_ok: bool = False) -> None:
        raise FileNotFoundError(self)

    monkeypatch.setattr(Path, "unlink", goneUnlink)

    assert deleteOldLogFiles(tmp_path, 30, today) == []


def testAMissingFolderIsFine(tmp_path) -> None:
    assert deleteOldLogFiles(tmp_path / "missing", 30, today) == []


def testDailyFileDateReadsOnlyDailyNames() -> None:
    assert dailyFileDate(Path("netScope-2026-12-17.csv")) == date(2026, 12, 17)
    assert dailyFileDate(Path("netScope-dropouts.csv")) is None


def testRetentionDefaultsTo30Days() -> None:
    assert appConfig.defaultLogRetentionDays == 30
    assert logRetentionService.loadRetentionDays() == 30


def testASavedRetentionComesBackAndZeroIsAllowed() -> None:
    logRetentionService.saveRetentionDays(90)
    assert logRetentionService.loadRetentionDays() == 90

    logRetentionService.saveRetentionDays(0)
    assert logRetentionService.loadRetentionDays() == 0


def testABadSavedRetentionFallsBackToTheDefault() -> None:
    settingsService.writeValue(logRetentionService.retentionDaysKey, "lots")
    assert logRetentionService.loadRetentionDays() == 30

    settingsService.writeValue(logRetentionService.retentionDaysKey, -5)
    assert logRetentionService.loadRetentionDays() == 30
