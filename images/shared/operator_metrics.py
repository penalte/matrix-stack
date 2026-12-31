"""Emit Prometheus text for an existing collector. No network listener."""
import http.client
import os
from pathlib import Path
import ssl
import time

from archive_health import latest, drill_date
from environment import origin
from maintenance import TARGET, schedule, offsite


def worker_running(command):
    expected = [b"matrixctl", command.encode()]
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = path.read_bytes().rstrip(b"\0").split(b"\0")
        except OSError:
            continue
        if len(args) >= 2 and [args[-2].split(b"/")[-1], args[-1]] == expected:
            return True
    return False


def collect(role, version, tls):
    def emit(metric, value, **labels):
        fields = ",".join(f'{k}="{v}"' for k, v in dict(role=role, **labels).items())
        print(f"matrix_stack_{metric}{{{fields}}} {value}")

    now = time.time()
    emit("collection_timestamp_seconds", int(now))
    scheduled = bool(schedule()[0])
    emit("backup_scheduled", int(scheduled))
    if scheduled:
        for cmd in ["scheduler"] + (["uploader"] if offsite.enabled() else []):
            emit("worker_up", int(worker_running(cmd)), worker=cmd)
    for path in (Path("/data"), TARGET):
        if path.is_mount():
            stat = os.statvfs(path)
            emit("free_bytes", stat.f_bavail * stat.f_frsize, volume=path.name)
            emit("total_bytes", stat.f_blocks * stat.f_frsize, volume=path.name)
    parent = TARGET / ("scheduled-" + role)
    mounted = TARGET.is_mount() and not parent.is_symlink()
    result = latest(parent, role, version)[0] if mounted else None
    emit("backup_valid", int(result is not None))
    if result:
        emit("backup_age_seconds", int(now - result[0]))
    if mounted:
        drill = drill_date(TARGET, role)
        emit("restore_drill_timestamp_seconds", int(drill.timestamp()) if drill else 0)
        pending = []
        for folder in parent.glob("*Z"):
            if not folder.is_symlink():
                try:
                    pending.append((folder / ".pending-upload").lstat().st_mtime)
                except FileNotFoundError:
                    pass
        emit("pending_uploads", len(pending))
        emit("oldest_pending_seconds", int(now - min(pending, default=now)))
    if role == "matrix-rtc":
        from calls import query
        counts = query()
        emit("calls_query_ok", int(counts is not None))
        if counts:
            emit("rooms", counts[0])
            emit("participants", counts[1])
    if tls:
        for key in ("MATRIX_PUBLIC_URL", "MATRIX_RTC_URL"):
            url = origin(key, required=False)
            if url and url.scheme == "https":
                conn = http.client.HTTPSConnection(url.hostname, url.port, timeout=5)
                try:
                    conn.connect()
                    expiry = ssl.cert_time_to_seconds(conn.sock.getpeercert()["notAfter"])
                except (OSError, KeyError, ValueError):
                    expiry = 0
                finally:
                    conn.close()
                emit("certificate_expiry_timestamp_seconds", int(expiry), endpoint=key)
