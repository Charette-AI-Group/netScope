"""Background thread that hosts the local TCP listener for the elevated ETW helper."""

from __future__ import annotations

import logging
import socket
import threading
import time

from PySide6.QtCore import QObject, QThread, Signal

from netScope import appConfig
from netScope.services.activity.detailedSpeedsService import (
    HelperLauncher,
    createLoopbackServer,
    currentPid,
    encodeStopMessage,
    generateToken,
    launchElevatedHelper,
    parseHelperLine,
    verifyAuthToken,
)

logger = logging.getLogger(__name__)


class DetailedSpeedsWorker(QThread):
    """Launches the elevated ETW helper and streams per-connection speed samples."""

    connected = Signal()
    speedsUpdated = Signal(object)
    canceled = Signal()
    workerError = Signal(str)

    def __init__(
        self,
        launcher: HelperLauncher = launchElevatedHelper,
        connectTimeoutSeconds: float = appConfig.detailedSpeedsConnectTimeoutSeconds,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._launcher = launcher
        self._connectTimeout = max(0.2, float(connectTimeoutSeconds))
        self._stopEvent = threading.Event()
        self._lock = threading.Lock()
        self._serverSocket: socket.socket | None = None
        self._clientSocket: socket.socket | None = None

    def requestStop(self) -> None:
        """Ask the helper and this thread to stop promptly."""
        self._stopEvent.set()
        with self._lock:
            client = self._clientSocket
            server = self._serverSocket
        if client is not None:
            try:
                client.sendall(encodeStopMessage())
            except OSError:
                pass
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if server is not None:
            try:
                server.close()
            except OSError:
                pass

    def run(self) -> None:
        token = generateToken()
        server = createLoopbackServer()
        with self._lock:
            self._serverSocket = server
        try:
            port = int(server.getsockname()[1])
            launch = self._launcher(port, token, currentPid())
            if not launch.started:
                if launch.canceled:
                    self.canceled.emit()
                else:
                    self.workerError.emit(f"Could not start Detailed Speeds: {launch.errorMessage}")
                return

            client = self._acceptAuthenticatedClient(server, token)
            if client is None:
                if not self._stopEvent.is_set():
                    self.canceled.emit()
                return

            with self._lock:
                self._clientSocket = client
            self.connected.emit()
            self._readLoop(client)
        except Exception as error:  # noqa: BLE001
            if not self._stopEvent.is_set():
                logger.exception("Detailed Speeds worker failed")
                self.workerError.emit(f"Detailed Speeds stopped unexpectedly: {error}")
        finally:
            self._closeSockets()

    def _acceptAuthenticatedClient(
        self, server: socket.socket, expectedToken: str
    ) -> socket.socket | None:
        deadline = time.monotonic() + self._connectTimeout
        server.settimeout(0.25)
        while not self._stopEvent.is_set() and time.monotonic() < deadline:
            try:
                client, _addr = server.accept()
            except TimeoutError:
                continue
            except OSError:
                return None

            if self._authenticate(client, expectedToken):
                return client
            try:
                client.close()
            except OSError:
                pass
        return None

    def _authenticate(self, client: socket.socket, expectedToken: str) -> bool:
        try:
            client.settimeout(2.0)
            line = self._readSingleLine(client)
            if line is None:
                return False
            message = parseHelperLine(line)
            if message is None or message.kind != "auth":
                return False
            return verifyAuthToken(message.token, expectedToken)
        except OSError:
            return False

    def _readSingleLine(self, client: socket.socket) -> str | None:
        chunks: list[bytes] = []
        total = 0
        while total < 4096:
            byte = client.recv(1)
            if not byte:
                return None
            if byte == b"\n":
                return b"".join(chunks).decode("utf-8", errors="replace")
            chunks.append(byte)
            total += 1
        return None

    def _readLoop(self, client: socket.socket) -> None:
        client.settimeout(0.5)
        buffer = b""
        while not self._stopEvent.is_set():
            try:
                chunk = client.recv(8192)
            except TimeoutError:
                continue
            except OSError:
                break
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                rawLine, buffer = buffer.split(b"\n", 1)
                message = parseHelperLine(rawLine.decode("utf-8", errors="replace"))
                if message is None:
                    continue
                if message.kind == "speeds":
                    self.speedsUpdated.emit(list(message.samples))
                elif message.kind == "error":
                    self.workerError.emit(message.errorMessage)
                    return

    def _closeSockets(self) -> None:
        with self._lock:
            client, self._clientSocket = self._clientSocket, None
            server, self._serverSocket = self._serverSocket, None
        for sock in (client, server):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
