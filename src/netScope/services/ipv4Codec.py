"""Convert IPv4 text to and from the number form the Windows IP Helper API uses.

Windows wants an IPv4 address as a 32-bit number whose bytes are in network
order (the order they are written: 1.2.3.4 -> bytes 1, 2, 3, 4). On a
little-endian PC that number is int.from_bytes(bytes, "little").
"""

from __future__ import annotations

import socket


def ipv4ToNetworkDword(address: str) -> int:
    """Turn "1.2.3.4" into the number Windows expects (raises OSError if not IPv4)."""
    return int.from_bytes(socket.inet_aton(address), "little")


def networkDwordToIpv4(value: int) -> str:
    """Turn a Windows IPv4 number back into "1.2.3.4" text."""
    return socket.inet_ntoa((value & 0xFFFFFFFF).to_bytes(4, "little"))
