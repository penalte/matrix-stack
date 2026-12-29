"""Read-only checks of configured, public Matrix origins."""
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import ipaddress
import tarfile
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
        probe(public, "/_matrix/client/versions", lambda data: bool(data.get("versions"))),
        probe(public, "/auth/.well-known/openid-configuration",
              lambda data: data.get("issuer", "").rstrip("/") == public.url + "/auth"),
    ]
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
    from settings import regular_file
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
        found = False
        for marker in sorted(parent.glob("*Z/.scheduled"), reverse=True):
            folder = marker.parent
            try:
                if folder.is_symlink() or marker.is_symlink() or marker.read_text() != role:
                    raise ValueError
                with regular_file(folder / (role + ".json")) as stream:
                    meta = json.load(stream)
                stamp = datetime.fromisoformat(meta["created"])
                with regular_file(folder / (role + ".tar")) as stream:
                    size = os.fstat(stream.fileno()).st_size
                if (meta["role"] != role or not re.fullmatch(r"[a-zA-Z0-9._-]{1,128}", meta["version"])
                        or not re.fullmatch(r"[0-9a-f]{64}", meta["sha256"])
                        or not isinstance(meta["logical"], bool) or stamp.tzinfo is None
                        or size < 1024 or size % 512 or size != meta.get("size", size)):
                    raise ValueError
                if deep:
                    from snapshots import snapshot
                    snapshot("backup verify", role, version, folder)
                age = (datetime.now(timezone.utc) - stamp).total_seconds() / 3600
                print("Newest scheduled archive age (hours):", round(age, 2), "version:", meta["version"])
                found = True
                if age < 0 or age > 26:
                    warnings.append("Scheduled archive outside 0-26 hour window")
                if meta["version"] != version:
                    print("Restore with the original image version")
                break
            except (TypeError, ValueError, KeyError, OSError, SystemExit, tarfile.TarError) as exc:
                if isinstance(exc, SystemExit):
                    warnings.append(str(exc))
                warnings.append("Invalid scheduled archive metadata")
                break
        if not found and (strict or schedule()[0]):
            warnings.append("No scheduled archive found")
    for warning in warnings:
        print("Warning:", warning)
    if strict and warnings:
        raise SystemExit(1)
