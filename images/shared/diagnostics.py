"""Read-only checks of configured, public Matrix origins."""
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import ipaddress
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
        probe(public, "/_matrix/client/versions", lambda data: bool(data.get("versions"))),
        probe(public, "/auth/.well-known/openid-configuration",
              lambda data: data.get("issuer", "").rstrip("/") == public.url + "/auth"),
    ]
    if rtc:
        results.append(probe(rtc, "/livekit/jwt/healthz"))
    if not all(results):
        raise SystemExit("Public checks failed. Check split DNS, TLS and reverse proxy routes.")


def proxy_status():
    from environment import proxy_trust
    if not proxy_trust():
        print("Proxy trust unset. Check the immediate peer before enabling forwarded client addresses.")
        return
    network = ipaddress.ip_network(os.environ["MATRIX_PROXY_CIDR"])
    print("Configured proxy trust:", network)
    if network.num_addresses > 1:
        print("Review every address in this trusted range. Prefer a single verified proxy.")


def backup_status(role, version, strict=False):
    from maintenance import TARGET, pending_limit, schedule
    warnings = []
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
        pending = list(parent.glob("*Z/.pending-upload"))
        print("Pending uploads:", len(pending), "limit:", pending_limit() or "unlimited")
        if pending:
            warnings.append("Pending uploads. Resolve before upgrading")
        found = False
        for marker in sorted(parent.glob("*Z/.scheduled"), reverse=True):
            folder = marker.parent
            try:
                if folder.is_symlink() or marker.is_symlink() or marker.read_text() != role:
                    raise ValueError
                meta = json.loads((folder / (role + ".json")).read_text())
                stamp = datetime.fromisoformat(meta["created"])
                if meta["role"] != role or not (folder / (role + ".tar")).is_file():
                    raise ValueError
                age = (datetime.now(timezone.utc) - stamp).total_seconds() / 3600
                print("Newest scheduled archive age (hours):", round(age, 2), "version:", meta["version"])
                found = True
                if age < 0 or age > 26:
                    warnings.append("Scheduled archive outside 0-26 hour window")
                if meta["version"] != version:
                    print("Restore with the original image version")
                break
            except (TypeError, ValueError, KeyError, OSError):
                warnings.append("Invalid scheduled archive metadata")
                break
        if not found and (strict or schedule()[0]):
            warnings.append("No scheduled archive found")
    for warning in warnings:
        print("Warning:", warning)
    if strict and warnings:
        raise SystemExit(1)
