"""Validated deployment settings from the container environment.

Both images take their deployment settings from environment variables. Each
helper returns a checked value or stops startup with a message that names the
variable and the format it expects.
"""

from dataclasses import dataclass
import ipaddress
import os
import re
import sys
from urllib.parse import urlsplit


DNS_NAME = re.compile(r"[a-z0-9][a-z0-9.-]*")
PUBLIC_NETLOC = re.compile(r"[a-z0-9][a-z0-9.-]*(?::[0-9]+)?")
INTERNAL_NETLOC = re.compile(r"[a-z0-9][a-z0-9._-]*(?::[0-9]+)?")


@dataclass(frozen=True)
class Origin:
    """A scheme, host and port without a path, such as https://chat.example.org."""

    scheme: str
    hostname: str
    netloc: str
    port: int

    @property
    def url(self):
        return f"{self.scheme}://{self.netloc}"

    @property
    def websocket(self):
        return f"{'wss' if self.scheme == 'https' else 'ws'}://{self.netloc}"


@dataclass(frozen=True)
class TurnServer:
    """An external TURN relay that shares the secret in /data/secrets/turn."""

    host: str
    relays: tuple

    def uris(self):
        return [
            f"turns:{self.host}:{port}?transport=tcp" if protocol == "tls"
            else f"turn:{self.host}:{port}?transport=udp"
            for protocol, port in self.relays
        ]


def warn(message):
    print(f"Warning: {message}", file=sys.stderr)


def server_name():
    name = os.getenv("MATRIX_SERVER_NAME", "")
    if not DNS_NAME.fullmatch(name):
        raise SystemExit("Set MATRIX_SERVER_NAME to a lowercase DNS name, such as example.org")
    return name


def origin(variable, *, required=True, internal=False):
    """Read an origin such as https://chat.example.org.

    Public origins use HTTPS, except http://localhost for local tests. Internal
    origins connect containers on a private network, so they may use plain HTTP
    and Docker service names.
    """
    raw = os.getenv(variable, "").rstrip("/")
    if not raw:
        if required:
            raise SystemExit(f"Set {variable} to an HTTPS URL, such as https://chat.example.org")
        return None
    parts = urlsplit(raw)
    if internal:
        expected, pattern = "an HTTP or HTTPS origin, such as http://matrix-rtc:8080", INTERNAL_NETLOC
    else:
        expected, pattern = "an HTTPS origin, or http://localhost for local tests", PUBLIC_NETLOC
    plain_http_allowed = internal or parts.hostname == "localhost"
    if (parts.scheme not in ("https", "http") or not parts.hostname
            or parts.path or parts.query or parts.fragment
            or (parts.scheme == "http" and not plain_http_allowed)
            or not pattern.fullmatch(parts.netloc)):
        raise SystemExit(f"{variable} must be {expected}, without a path")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise SystemExit(f"{variable} must use a valid TCP port") from None
    return Origin(parts.scheme, parts.hostname, parts.netloc, port)


def require_separate_hosts(homeserver, rtc):
    # Synapse forwards /_matrix/.../rtc/livekit/ requests to the RTC origin, so
    # sharing the homeserver's origin would send them straight back to Synapse.
    if (homeserver.hostname, homeserver.port) == (rtc.hostname, rtc.port):
        raise SystemExit(
            "MATRIX_RTC_URL needs its own hostname, such as rtc.example.org. "
            "It cannot share the homeserver's address in MATRIX_PUBLIC_URL."
        )


def proxy_trust():
    """Return nginx directives that trust X-Forwarded-For from MATRIX_PROXY_CIDR."""
    proxy = os.getenv("MATRIX_PROXY_CIDR", "")
    if not proxy:
        warn("MATRIX_PROXY_CIDR is unset. Behind a reverse proxy, per-IP limits see the proxy address.")
        return ""
    try:
        subnet = ipaddress.ip_network(proxy)
    except ValueError:
        try:
            network = ipaddress.ip_network(proxy, strict=False)
        except ValueError:
            raise SystemExit("MATRIX_PROXY_CIDR must be an IPv4 or IPv6 address or CIDR") from None
        raise SystemExit(
            f"MATRIX_PROXY_CIDR {proxy} has host bits set. Use {proxy.split('/')[0]} for one proxy, "
            f"or {network} only if every address in that network is a trusted proxy"
        ) from None
    return f"set_real_ip_from {subnet};\n        real_ip_header X-Forwarded-For;"


def ip_address(variable):
    raw = os.getenv(variable)
    if not raw:
        return None
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        raise SystemExit(f"{variable} must be a single IPv4 or IPv6 address") from None


def port(variable):
    raw = os.getenv(variable)
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        raise SystemExit(f"{variable} must be a port number") from None
    if not 1 <= value <= 65535:
        raise SystemExit(f"{variable} must be between 1 and 65535")
    return value


def turn_server():
    host = os.getenv("MATRIX_TURN_HOST")
    if not host:
        return None
    if not DNS_NAME.fullmatch(host):
        raise SystemExit("MATRIX_TURN_HOST must be a lowercase DNS hostname")
    relays = tuple(
        (protocol, number)
        for protocol, number in (("udp", port("MATRIX_TURN_UDP_PORT")), ("tls", port("MATRIX_TURN_TLS_PORT")))
        if number
    )
    if not relays:
        raise SystemExit("Set MATRIX_TURN_UDP_PORT, MATRIX_TURN_TLS_PORT or both with MATRIX_TURN_HOST")
    return TurnServer(host, relays)
