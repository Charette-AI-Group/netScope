"""Plain data for active network connections and per-connection speeds - no Qt."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ConnectionEntry:
    """One program talking to one remote address, port and protocol.

    Several sockets of the same kind are counted together in connectionCount.
    remoteHost is "" while the name is not known (yet).
    receivingKbps and sendingKbps are None in basic mode, or numbers in Detailed Speeds mode.
    """

    programName: str
    remoteIp: str
    remoteHost: str
    remotePort: int
    protocol: str
    connectionCount: int
    receivingKbps: float | None = None
    sendingKbps: float | None = None


@dataclass(frozen=True, slots=True)
class ConnectionSpeedSample:
    """One second of measured traffic for a program and remote destination."""

    programName: str
    remoteIp: str
    remotePort: int
    protocol: str
    receivingKbps: float
    sendingKbps: float
