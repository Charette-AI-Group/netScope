"""Launch the elevated ETW helper, verify its local TCP stream, and merge speeds."""

from __future__ import annotations

import ctypes
import hmac
import json
import logging
import os
import secrets
import socket
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from netScope import appConfig
from netScope.models.connectionEntry import ConnectionEntry, ConnectionSpeedSample
from netScope.services.activity.connectionsService import HostLookup, systemName, unknownName

logger = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000
shellExecuteSuccessThreshold = 32
ambiguousNames = {unknownName, systemName}


@dataclass(frozen=True, slots=True)
class LaunchResult:
    """Outcome of asking Windows to start the elevated helper."""

    started: bool
    canceled: bool = False
    errorMessage: str = ""
    process: subprocess.Popen[bytes] | None = None


@dataclass(frozen=True, slots=True)
class HelperMessage:
    """One decoded JSON line sent by the elevated helper."""

    kind: str
    token: str = ""
    samples: tuple[ConnectionSpeedSample, ...] = ()
    errorMessage: str = ""


HelperLauncher = Callable[[int, str, int], LaunchResult]


def generateToken() -> str:
    return secrets.token_hex(16)


def isElevated() -> bool:
    """True if this process already has Administrator rights."""
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def helperScriptPath() -> Path:
    return Path(__file__).resolve().with_name("etwHelperMain.py")


def sourceRootPath() -> Path:
    return Path(__file__).resolve().parents[2]


def buildHelperArguments(port: int, token: str, parentPid: int) -> list[str]:
    if getattr(sys, "frozen", False):
        # A frozen NetScope.exe is not python.exe: start the exe again and let
        # main.py hand these arguments to the helper (see --etw-helper).
        return [
            "--etw-helper",
            "--port",
            str(port),
            "--token",
            token,
            "--parent-pid",
            str(parentPid),
            "--interval",
            str(appConfig.detailedSpeedsIntervalSeconds),
        ]
    return [
        str(helperScriptPath()),
        "--port",
        str(port),
        "--token",
        token,
        "--parent-pid",
        str(parentPid),
        "--src-dir",
        str(sourceRootPath()),
        "--interval",
        str(appConfig.detailedSpeedsIntervalSeconds),
    ]


def launchElevatedHelper(port: int, token: str, parentPid: int) -> LaunchResult:
    """Start the ETW helper directly if already Admin, otherwise via UAC (ShellExecuteW)."""
    args = buildHelperArguments(port, token, parentPid)
    if isElevated():
        try:
            proc = subprocess.Popen(
                [sys.executable, *args],
                cwd=str(sourceRootPath()),
                creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            return LaunchResult(started=True, process=proc)
        except OSError as error:
            return LaunchResult(started=False, errorMessage=str(error))

    if sys.platform != "win32":
        return LaunchResult(started=False, errorMessage="Detailed Speeds requires Windows.")

    params = subprocess.list2cmdline(args)
    result = ctypes.windll.shell32.ShellExecuteW(
        None,
        "runas",
        sys.executable,
        params,
        str(sourceRootPath()),
        0,  # SW_HIDE - no console window
    )
    if result <= shellExecuteSuccessThreshold:
        return LaunchResult(started=False, canceled=True)
    return LaunchResult(started=True)


# ---- JSON line protocol ----


def encodeAuthMessage(token: str) -> bytes:
    return (json.dumps({"type": "auth", "token": token}) + "\n").encode("utf-8")


def encodeStopMessage() -> bytes:
    return (json.dumps({"type": "stop"}) + "\n").encode("utf-8")


def encodeErrorMessage(message: str) -> bytes:
    return (json.dumps({"type": "error", "message": message}) + "\n").encode("utf-8")


def encodeSpeedsMessage(samples: Sequence[ConnectionSpeedSample]) -> bytes:
    payload = {
        "type": "speeds",
        "entries": [
            {
                "programName": s.programName,
                "remoteIp": s.remoteIp,
                "remotePort": s.remotePort,
                "protocol": s.protocol,
                "receivingKbps": round(s.receivingKbps, 3),
                "sendingKbps": round(s.sendingKbps, 3),
            }
            for s in samples
        ],
    }
    return (json.dumps(payload) + "\n").encode("utf-8")


def parseHelperLine(line: str) -> HelperMessage | None:
    """Parse one JSON line from the helper, returning None for malformed lines."""
    text = line.strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    kind = data.get("type")
    if kind == "auth" and isinstance(data.get("token"), str):
        return HelperMessage(kind="auth", token=data["token"])
    if kind == "error" and isinstance(data.get("message"), str):
        return HelperMessage(kind="error", errorMessage=data["message"])
    if kind == "speeds" and isinstance(data.get("entries"), list):
        samples: list[ConnectionSpeedSample] = []
        for item in data["entries"]:
            sample = _parseSampleDict(item)
            if sample is not None:
                samples.append(sample)
        return HelperMessage(kind="speeds", samples=tuple(samples))
    return None


def _parseSampleDict(item: object) -> ConnectionSpeedSample | None:
    if not isinstance(item, dict):
        return None
    try:
        return ConnectionSpeedSample(
            programName=str(item["programName"]),
            remoteIp=str(item["remoteIp"]),
            remotePort=int(item["remotePort"]),
            protocol=str(item["protocol"]),
            receivingKbps=max(0.0, float(item["receivingKbps"])),
            sendingKbps=max(0.0, float(item["sendingKbps"])),
        )
    except KeyError, TypeError, ValueError:
        return None


def verifyAuthToken(provided: str, expected: str) -> bool:
    return bool(expected) and hmac.compare_digest(provided, expected)


def createLoopbackServer() -> socket.socket:
    """Bind a TCP listener on 127.0.0.1 with an OS-chosen free port."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(2)
    return server


# ---- merging Option A connections with Option B speeds ----


def mergeSpeeds(
    connections: Sequence[ConnectionEntry],
    speeds: Sequence[ConnectionSpeedSample],
    hostLookup: HostLookup | None = None,
) -> list[ConnectionEntry]:
    """Attach live Kbps speeds to active connections and include busy ETW-only entries."""
    byExact: dict[tuple[str, str, int, str], list[float]] = {}
    byEndpoint: dict[tuple[str, int, str], tuple[str, list[float]]] = {}
    for sample in speeds:
        exactKey = (
            sample.programName.lower(),
            sample.remoteIp,
            sample.remotePort,
            sample.protocol,
        )
        pair = byExact.get(exactKey)
        if pair is None:
            byExact[exactKey] = [sample.receivingKbps, sample.sendingKbps]
        else:
            pair[0] += sample.receivingKbps
            pair[1] += sample.sendingKbps

        endpointKey = (sample.remoteIp, sample.remotePort, sample.protocol)
        if endpointKey not in byEndpoint:
            byEndpoint[endpointKey] = (
                sample.programName,
                [sample.receivingKbps, sample.sendingKbps],
            )
        else:
            existingName, totals = byEndpoint[endpointKey]
            totals[0] += sample.receivingKbps
            totals[1] += sample.sendingKbps
            if existingName in ambiguousNames and sample.programName not in ambiguousNames:
                byEndpoint[endpointKey] = (sample.programName, totals)

    usedExact: set[tuple[str, str, int, str]] = set()
    usedEndpoints: set[tuple[str, int, str]] = set()
    merged: list[ConnectionEntry] = []

    for entry in connections:
        exactKey = (
            entry.programName.lower(),
            entry.remoteIp,
            entry.remotePort,
            entry.protocol,
        )
        endpointKey = (entry.remoteIp, entry.remotePort, entry.protocol)
        programName = entry.programName
        recvKbps = 0.0
        sendKbps = 0.0

        if exactKey in byExact:
            recvKbps, sendKbps = byExact[exactKey]
            usedExact.add(exactKey)
            usedEndpoints.add(endpointKey)
        elif entry.programName in ambiguousNames and endpointKey in byEndpoint:
            betterName, totals = byEndpoint[endpointKey]
            programName = betterName
            recvKbps, sendKbps = totals
            usedEndpoints.add(endpointKey)
            usedExact.add((betterName.lower(), entry.remoteIp, entry.remotePort, entry.protocol))

        merged.append(
            ConnectionEntry(
                programName=programName,
                remoteIp=entry.remoteIp,
                remoteHost=entry.remoteHost,
                remotePort=entry.remotePort,
                protocol=entry.protocol,
                connectionCount=entry.connectionCount,
                receivingKbps=recvKbps,
                sendingKbps=sendKbps,
            )
        )

    for (progLower, remoteIp, remotePort, protocol), (recvKbps, sendKbps) in byExact.items():
        endpointKey = (remoteIp, remotePort, protocol)
        if (progLower, remoteIp, remotePort, protocol) in usedExact or endpointKey in usedEndpoints:
            continue
        displayName = next(
            (
                s.programName
                for s in speeds
                if s.programName.lower() == progLower
                and s.remoteIp == remoteIp
                and s.remotePort == remotePort
                and s.protocol == protocol
            ),
            progLower,
        )
        remoteHost = hostLookup.lookup(remoteIp) if hostLookup is not None else ""
        merged.append(
            ConnectionEntry(
                programName=displayName,
                remoteIp=remoteIp,
                remoteHost=remoteHost,
                remotePort=remotePort,
                protocol=protocol,
                connectionCount=1,
                receivingKbps=recvKbps,
                sendingKbps=sendKbps,
            )
        )

    merged.sort(
        key=lambda e: (
            -((e.receivingKbps or 0.0) + (e.sendingKbps or 0.0)),
            e.programName.lower(),
            (e.remoteHost or e.remoteIp).lower(),
            e.remotePort,
            e.protocol,
        )
    )
    return merged


def currentPid() -> int:
    return os.getpid()
