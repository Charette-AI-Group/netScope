"""Plain data about the network this PC is using right now - no Qt."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ActiveNetworkInfo:
    """The network that carries this PC's internet traffic.

    networkName is the name Windows gives the network (often the Wi-Fi name,
    for example "NemoStarlink"). It is "" when Windows does not tell it.
    adapterName is the adapter used, for example "Wi-Fi" or "Ethernet".
    gatewayIp is the router address, or "" when there is none.
    """

    networkName: str = ""
    adapterName: str = ""
    gatewayIp: str = ""
    isConnected: bool = False

    def displayText(self) -> str:
        """For example "Wi-Fi — NemoStarlink (Router: 192.168.1.1)", or "Offline"."""
        if not self.isConnected:
            return "Offline"
        parts = [part for part in (self.adapterName, self.networkName) if part]
        # Do not repeat the name when Windows uses the adapter name as network name.
        if len(parts) == 2 and parts[0].lower() == parts[1].lower():
            parts = parts[:1]
        text = " — ".join(parts) if parts else "Connected"
        if self.gatewayIp:
            text += f" (Router: {self.gatewayIp})"
        return text
