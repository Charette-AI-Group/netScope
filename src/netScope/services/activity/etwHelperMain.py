"""Elevated helper entry point: streams per-connection ETW speeds to NetScope over 127.0.0.1.

Launched by NetScope via ShellExecuteW("runas", ...) when the user clicks
"Detailed Speeds (Admin)". Exits promptly when the parent asks it to stop,
disconnects, or disappears.
"""

from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)


def parseArgs(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="NetScope elevated ETW helper")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--token", type=str, required=True)
    parser.add_argument("--parent-pid", dest="parentPid", type=int, required=True)
    parser.add_argument("--src-dir", dest="srcDir", type=str, default="")
    parser.add_argument("--interval", type=float, default=1.0)
    return parser.parse_args(argv)


def _watchParentSocket(sock: socket.socket, stopEvent: threading.Event) -> None:
    """Wait for a stop command or disconnect from the parent NetScope process."""
    try:
        reader = sock.makefile("r", encoding="utf-8", errors="replace")
        for line in reader:
            if '"stop"' in line:
                break
    except OSError:
        pass
    finally:
        stopEvent.set()


def runHelper(port: int, token: str, parentPid: int, intervalSeconds: float) -> int:
    import psutil

    from netScope import appConfig
    from netScope.services.activity.detailedSpeedsService import (
        encodeAuthMessage,
        encodeErrorMessage,
        encodeSpeedsMessage,
    )
    from netScope.services.activity.etwEventParser import TrafficAggregator
    from netScope.services.activity.etwNetworkTracer import EtwNetworkTracer

    stopEvent = threading.Event()
    sock = socket.create_connection(("127.0.0.1", port), timeout=10.0)
    sock.settimeout(None)
    tracer: EtwNetworkTracer | None = None
    try:
        sock.sendall(encodeAuthMessage(token))
        watcher = threading.Thread(
            target=_watchParentSocket, args=(sock, stopEvent), name="netScopeWatch", daemon=True
        )
        watcher.start()

        aggregator = TrafficAggregator()
        tracer = EtwNetworkTracer(aggregator.record, sessionName=appConfig.etwSessionName)
        try:
            tracer.start()
        except Exception as error:  # noqa: BLE001
            sock.sendall(encodeErrorMessage(f"Could not start Windows traffic tracing: {error}"))
            return 1

        waitSeconds = max(0.2, intervalSeconds)
        lastFlush = time.monotonic()
        while not stopEvent.is_set():
            if stopEvent.wait(waitSeconds):
                break
            if not psutil.pid_exists(parentPid):
                break
            now = time.monotonic()
            elapsed = max(0.05, now - lastFlush)
            lastFlush = now
            samples = aggregator.flush(elapsed)
            try:
                sock.sendall(encodeSpeedsMessage(samples))
            except OSError:
                break
        return 0
    finally:
        stopEvent.set()
        if tracer is not None:
            tracer.stop()
        try:
            sock.close()
        except OSError:
            pass


def main(argv: list[str] | None = None) -> int:
    args = parseArgs(argv)
    if args.srcDir:
        srcPath = str(Path(args.srcDir).resolve())
        if srcPath not in sys.path:
            sys.path.insert(0, srcPath)
    logging.basicConfig(level=logging.WARNING)
    try:
        return runHelper(args.port, args.token, args.parentPid, args.interval)
    except Exception:  # noqa: BLE001
        logger.exception("ETW helper failed")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
