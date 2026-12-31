"""Read-only checks of configured, public Matrix origins."""
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import ipaddress
import re
import socket
import ssl

from environment import origin, server_name


def probe(endpoint, path, expected=None):
    host = endpoint.hostname
    try:
        socket.getaddrinfo(host, endpoint.port, type=socket.SOCK_STREAM)
        print(f"DNS OK {host}")
        cls = http.client.HTTPSConnection if endpoint.scheme == "https" else http.client.HTTPConnection
        connection = cls(host, endpoint.port, timeout=6)
        try:
            connection.connect()
            if endpoint.scheme == "https":
                expiry = ssl.cert_time_to_seconds(connection.sock.getpeercert()["notAfter"])
                days = int((expiry - datetime.now(timezone.utc).timestamp()) // 86400)
                print(f"TLS OK {host}, expires in {days} days")
            connection.request("GET", path)
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}")
            if expected and not expected(json.loads(response.read(1048576))):
                raise ValueError("unexpected discovery response")
        finally:
            connection.close()
        print(f"OK {host}{path}")
        return True
    except (OSError, ValueError, TypeError, AttributeError, http.client.HTTPException) as error:
        print(f"Failed {host}{path} ({type(error).__name__})")
        return False


def public_checks():
    from environment import Origin
    public = origin("MATRIX_PUBLIC_URL")
    rtc = origin("MATRIX_RTC_URL", required=False)
    name = server_name()
    discovery = public if name == public.hostname else Origin("https", name, name, 443)

    def valid_client(data):
        if data.get("m.homeserver", {}).get("base_url", "").rstrip("/") != public.url:
            return False
        return not rtc or any(item.get("livekit_service_url", "").rstrip("/") == rtc.url + "/livekit/jwt"
                              for item in data.get("org.matrix.msc4143.rtc_foci", []))

    results = [
        probe(discovery, "/.well-known/matrix/client", valid_client),
        probe(discovery, "/.well-known/matrix/server",
              lambda data: data.get("m.server") == f"{public.hostname}:{public.port}"),
        probe(public, "/_matrix/client/versions", lambda data: bool(data.get("versions"))),
        probe(public, "/auth/.well-known/openid-configuration",
              lambda data: data.get("issuer", "").rstrip("/") == public.url + "/auth"),
    ]
    support = Path("/run/matrix-suite/well-known-support.json")
    if support.exists():
        results.append(probe(discovery, "/.well-known/matrix/support",
                             lambda data: data == json.loads(support.read_text())))
    if rtc:
        results.append(probe(rtc, "/livekit/jwt/healthz"))
    if not all(results):
        raise SystemExit("Public checks failed. Check split DNS, TLS and reverse proxy routes.")


def proxy_status(role):
    nginx = (Path("/run") / role / "nginx.conf").read_text()
    trusted = re.findall(r"^\s*set_real_ip_from\s+([^;\s]+)\s*;", nginx, re.M)
    if role == "matrix-rtc" or (Path("/data/config-admin/nginx.conf")).exists():
        print("Rendered nginx trusted peers:", ", ".join(trusted) or "none in main file")
        if role == "matrix-rtc" and os.getenv("MATRIX_PROXY_CIDR"):
            print("MATRIX_PROXY_CIDR applies only to Suite. Review RTC nginx overrides separately.")
        return
    if not os.getenv("MATRIX_PROXY_CIDR"):
        print("Proxy trust unset. Check the immediate peer before enabling forwarded client addresses.")
        return
    network = ipaddress.ip_network(os.environ["MATRIX_PROXY_CIDR"])
    if str(network) not in trusted:
        print("Proxy setting differs from rendered nginx. Review the active configuration.")
        return
    print("Configured proxy trust:", network)
    if network.num_addresses > 1:
        print("Review every address in this trusted range. Prefer a single verified proxy.")


def backup_status(role, version, strict=False, deep=False):
    from maintenance import TARGET, pending_limit, pending_versions, schedule
    from archive_health import latest, drill_date
    warnings = []
    for name in ("matrix-backup", "matrix-upload"):
        if (Path("/run") / role / (name + ".failed")).exists():
            warnings.append(name + " failed to start. Inspect the supervisor logs")
    for path in (Path("/data"), TARGET):
        if not path.is_mount():
            continue
        stat = os.statvfs(path)
        free = stat.f_bavail * stat.f_frsize
        print(path, "available GiB", round(free / 2**30, 2))
        if stat.f_bavail * 10 < stat.f_blocks:
            warnings.append(f"{path} below 10% free")
    parent = TARGET / ("scheduled-" + role)
    if not TARGET.is_mount():
        print("No /backup mount")
        if strict or schedule()[0]:
            warnings.append("Backup destination unavailable")
    elif parent.is_symlink():
        warnings.append("Unexpected backup directory link")
    else:
        pending = pending_versions(role)
        print("Pending uploads by version:", pending, "limit:", pending_limit() or "unlimited")
        if pending:
            warnings.append("Pending uploads. Resolve before upgrading")
        drill = drill_date(TARGET, role)
        print("Last successful restore drill:", drill.isoformat() if drill else "no valid record")
        result, errors = latest(parent, role, version, deep)
        warnings.extend(errors)
        if result:
            stamp, release = result
            age = (datetime.now(timezone.utc).timestamp() - stamp) / 3600
            print("Newest scheduled archive age (hours):", round(age, 2), "version:", release)
            if not 0 <= age <= 26:
                warnings.append("Scheduled archive outside 0-26 hour window")
            if release != version:
                print("Restore with the original image version")
        elif strict or schedule()[0]:
            warnings.append("No valid scheduled archive found")
    for warning in warnings:
        print("Warning:", warning)
    if strict and warnings:
        raise SystemExit(1)
