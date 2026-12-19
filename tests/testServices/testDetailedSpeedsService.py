"""Tests for the Detailed Speeds protocol, speed merging, and worker over loopback TCP."""

from __future__ import annotations

import socket
import threading

from netScope.models.connectionEntry import ConnectionEntry, ConnectionSpeedSample
from netScope.services.activity.detailedSpeedsService import (
    LaunchResult,
    encodeAuthMessage,
    encodeErrorMessage,
    encodeSpeedsMessage,
    mergeSpeeds,
    parseHelperLine,
    verifyAuthToken,
)
from netScope.services.activity.detailedSpeedsWorker import DetailedSpeedsWorker


class FakeLookup:
    def lookup(self, ip: str) -> str:
        return "dns.google" if ip == "8.8.8.8" else ""


def testJsonLineProtocolRoundTripAndValidation() -> None:
    authMsg = parseHelperLine(encodeAuthMessage("abc123").decode("utf-8"))
    assert authMsg is not None and authMsg.kind == "auth" and authMsg.token == "abc123"
    assert verifyAuthToken("abc123", "abc123")
    assert not verifyAuthToken("wrong", "abc123")

    sample = ConnectionSpeedSample("chrome.exe", "1.1.1.1", 443, "TCP", 125.5, 10.25)
    speedsMsg = parseHelperLine(encodeSpeedsMessage([sample]).decode("utf-8"))
    assert speedsMsg is not None and speedsMsg.kind == "speeds"
    assert speedsMsg.samples == (sample,)

    errMsg = parseHelperLine(encodeErrorMessage("Access denied").decode("utf-8"))
    assert errMsg is not None and errMsg.kind == "error" and errMsg.errorMessage == "Access denied"

    assert parseHelperLine("") is None
    assert parseHelperLine("not-json") is None
    assert parseHelperLine('{"type":"unknown"}') is None


def testMergeSpeedsMatchesExactUpgradesUnknownAndIncludesEtwOnly() -> None:
    connections = [
        ConnectionEntry("chrome.exe", "1.1.1.1", "one.one.one.one", 443, "TCP", 2),
        ConnectionEntry("Unknown", "52.1.2.3", "", 443, "TCP", 1),
        ConnectionEntry("idle.exe", "9.9.9.9", "", 443, "TCP", 1),
    ]
    speeds = [
        ConnectionSpeedSample("chrome.exe", "1.1.1.1", 443, "TCP", 50.0, 5.0),
        ConnectionSpeedSample("svchost.exe", "52.1.2.3", 443, "TCP", 200.0, 10.0),
        ConnectionSpeedSample("firefox.exe", "8.8.8.8", 443, "UDP", 120.0, 0.0),
    ]
    merged = mergeSpeeds(connections, speeds, hostLookup=FakeLookup())
    assert [e.programName for e in merged] == [
        "svchost.exe",
        "firefox.exe",
        "chrome.exe",
        "idle.exe",
    ]
    assert merged[0].receivingKbps == 200.0 and merged[0].sendingKbps == 10.0
    assert merged[1].remoteHost == "dns.google" and merged[1].connectionCount == 1
    assert merged[2].connectionCount == 2 and merged[2].receivingKbps == 50.0
    assert merged[3].receivingKbps == 0.0 and merged[3].sendingKbps == 0.0


def testWorkerAuthenticatesStreamsSpeedsAndStopsCleanly(qtbot) -> None:
    clientDone = threading.Event()
    sample = ConnectionSpeedSample("firefox.exe", "1.1.1.1", 443, "TCP", 88.5, 12.0)

    def fakeLauncher(port: int, token: str, _parentPid: int) -> LaunchResult:
        def runClient() -> None:
            # First try a bad token — worker must reject it and keep waiting.
            bad = socket.create_connection(("127.0.0.1", port), timeout=5)
            bad.sendall(encodeAuthMessage("wrong-token"))
            bad.close()

            # Now connect with the real token and send one speed batch.
            good = socket.create_connection(("127.0.0.1", port), timeout=5)
            good.sendall(encodeAuthMessage(token))
            good.sendall(encodeSpeedsMessage([sample]))
            try:
                good.settimeout(5)
                good.recv(1024)  # wait for stop or close
            except OSError:
                pass
            finally:
                good.close()
                clientDone.set()

        threading.Thread(target=runClient, daemon=True).start()
        return LaunchResult(started=True)

    worker = DetailedSpeedsWorker(launcher=fakeLauncher, connectTimeoutSeconds=5.0)
    connected: list[bool] = []
    got: list[list[ConnectionSpeedSample]] = []
    errors: list[str] = []
    worker.connected.connect(lambda: connected.append(True))
    worker.speedsUpdated.connect(got.append)
    worker.workerError.connect(errors.append)

    worker.start()
    qtbot.waitUntil(lambda: len(got) >= 1, timeout=5000)
    assert connected == [True]
    assert got[0] == [sample]
    assert errors == []

    worker.requestStop()
    assert worker.wait(5000)
    assert clientDone.wait(5.0)


def testWorkerReportsUacCancelWithoutError(qtbot) -> None:
    def canceledLauncher(_port: int, _token: str, _parentPid: int) -> LaunchResult:
        return LaunchResult(started=False, canceled=True)

    worker = DetailedSpeedsWorker(launcher=canceledLauncher, connectTimeoutSeconds=2.0)
    canceled: list[bool] = []
    errors: list[str] = []
    worker.canceled.connect(lambda: canceled.append(True))
    worker.workerError.connect(errors.append)

    worker.start()
    qtbot.waitUntil(lambda: canceled == [True], timeout=5000)
    assert worker.wait(5000)
    assert errors == []


def testWorkerReportsHelperError(qtbot) -> None:
    def errorLauncher(port: int, token: str, _parentPid: int) -> LaunchResult:
        def runClient() -> None:
            sock = socket.create_connection(("127.0.0.1", port), timeout=5)
            sock.sendall(encodeAuthMessage(token))
            sock.sendall(encodeErrorMessage("ETW failed"))
            sock.close()

        threading.Thread(target=runClient, daemon=True).start()
        return LaunchResult(started=True)

    worker = DetailedSpeedsWorker(launcher=errorLauncher, connectTimeoutSeconds=5.0)
    errors: list[str] = []
    worker.workerError.connect(errors.append)
    worker.start()
    qtbot.waitUntil(lambda: errors == ["ETW failed"], timeout=5000)
    assert worker.wait(5000)
