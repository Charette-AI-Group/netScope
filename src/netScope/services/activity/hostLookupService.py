"""Find the name of a remote address (reverse DNS) without ever making anyone wait.

A lookup can take seconds, so it runs in a small pool of background threads.
lookup() answers at once: with the cached name if it is known, otherwise with
"" while the lookup is queued. A failed lookup is cached as "" too, so an
address that has no name is not asked again and again.
"""

from __future__ import annotations

import logging
import socket
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)

lookupWorkers = 4

Resolver = Callable[[str], str]


def reverseLookup(ip: str) -> str:
    """The host name of an address, or "" if it has none."""
    try:
        return socket.gethostbyaddr(ip)[0]
    except OSError, UnicodeError:
        return ""


class HostLookupService:
    """Cached, non-blocking reverse lookups."""

    def __init__(self, resolver: Resolver | None = None, maxWorkers: int = lookupWorkers) -> None:
        self._resolver = resolver or reverseLookup
        self._executor = ThreadPoolExecutor(
            max_workers=maxWorkers, thread_name_prefix="netScopeDns"
        )
        self._lock = threading.Lock()
        self._cache: dict[str, str] = {}
        self._pending: set[str] = set()
        self._closed = False

    def lookup(self, ip: str) -> str:
        """The cached name, or "" if not known yet (the lookup is started once)."""
        if not ip:
            return ""
        with self._lock:
            if ip in self._cache:
                return self._cache[ip]
            if ip in self._pending or self._closed:
                return ""
            self._pending.add(ip)
        try:
            self._executor.submit(self._resolve, ip)
        except RuntimeError:  # the pool was closed meanwhile
            with self._lock:
                self._pending.discard(ip)
        return ""

    def _resolve(self, ip: str) -> None:
        try:
            name = self._resolver(ip) or ""
        except Exception as error:  # noqa: BLE001 - a failed lookup is just "no name"
            logger.debug("Reverse lookup of %s failed: %s", ip, error)
            name = ""
        with self._lock:
            self._cache[ip] = name
            self._pending.discard(ip)

    def isResolved(self, ip: str) -> bool:
        with self._lock:
            return ip in self._cache

    def shutdown(self) -> None:
        """Stop the background lookups. Lookups still queued are dropped."""
        with self._lock:
            self._closed = True
        self._executor.shutdown(wait=False, cancel_futures=True)
