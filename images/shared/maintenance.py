"""Opt-in maintenance under the existing supervisor."""
from datetime import datetime, timezone
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

import offsite
from settings import regular_file, write
from snapshots import TARGET, check_mounts, snapshot


def metrics_enabled():
    value = os.getenv("MATRIX_METRICS") or "false"
    if value not in ("true", "false"):
        raise SystemExit("MATRIX_METRICS must be true or false")
    return value == "true"


def pending_limit():
    value = os.getenv("MATRIX_PENDING_LIMIT") or "0"
    if not value.isdecimal() or not 0 <= int(value) <= 365:
        raise SystemExit("MATRIX_PENDING_LIMIT must be 0 (unlimited) through 365")
    return int(value)


def schedule():
    pending_limit()
    when = os.getenv("MATRIX_BACKUP_TIME", "")
    if when and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", when):
        raise SystemExit("MATRIX_BACKUP_TIME must be HH:MM UTC or empty")
    keep = os.getenv("MATRIX_BACKUP_KEEP") or "7"
    if not keep.isdecimal() or not 1 <= int(keep) <= 365:
        raise SystemExit("MATRIX_BACKUP_KEEP must be 1 through 365")
    return when, int(keep)


def supervisor_config(config):
    if offsite.enabled() and not offsite.CONFIG.is_mount():
        raise SystemExit("MATRIX_OFFSITE requires /offsite mounted separately")
    if not schedule()[0]:
        return config
    if not TARGET.is_mount():
        raise SystemExit("Scheduled backups require a separate /backup mount")
    config += """
[program:matrix-backup]
command=/usr/local/bin/matrixctl scheduler
priority=90
autorestart=true
stopasgroup=true
killasgroup=true
redirect_stderr=true
stdout_logfile=/dev/stdout
stdout_logfile_maxbytes=0
"""

    if offsite.enabled():
        config += """
[program:matrix-upload]
command=/usr/local/bin/matrixctl uploader
priority=91
autorestart=true
stopasgroup=true
killasgroup=true
redirect_stderr=true
stdout_logfile=/dev/stdout
stdout_logfile_maxbytes=0
"""
    return config


@contextmanager
def rotation_lock(parent, wait=False):
    if parent.is_symlink() or parent.stat().st_uid != 0 or parent.stat().st_mode & 0o077:
        raise SystemExit("Scheduled directory must be private and root-owned")
    with os.fdopen(os.open(parent / ".lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another backup rotation is running") from None
        yield


def remove_abandoned(parent, role):
    """Delete unfinished archives of killed backups. Call only under the rotation lock."""
    expected = {".scheduled", ".pending-upload", role + ".json", role + ".tar"}
    for path in parent.iterdir():
        # Releases before 0.4.2 used tempfile's default tmp prefix.
        if (re.fullmatch(r"(?:\.partial-|tmp)[a-z0-9_]{8}", path.name) and path.is_dir() and not path.is_symlink()
                and not path.is_mount() and path.stat().st_uid == 0 and not path.stat().st_mode & 0o077
                and all(item.name in expected and item.is_file() and not item.is_symlink()
                        for item in path.iterdir())):
            shutil.rmtree(path)
            print("Removed an abandoned partial backup", path, flush=True)


def reason(error):
    """Describe a failure for the log. Commands are named without their arguments."""
    if isinstance(error, SystemExit):
        return str(error)
    if isinstance(error, subprocess.CalledProcessError):
        command = [str(part) for part in error.cmd]
        if "--" in command[:-1]:
            command = command[command.index("--") + 1:]  # Name the program that runuser started.
        return f"{Path(command[0]).name} exited with status {error.returncode}"
    return f"{type(error).__name__}: {error}"


def pending_versions(role):
    parent = TARGET / ("scheduled-" + role)
    if parent.is_symlink():
        raise SystemExit("Invalid scheduled backup directory")
    versions = {}
    for marker in parent.glob("*Z/.pending-upload"):
        version = "unknown"
        try:
            if marker.parent.is_symlink() or marker.is_symlink() or marker.read_text() != role:
                raise ValueError
            with regular_file(marker.parent / (role + ".json")) as stream:
                meta = json.load(stream)
            if meta["role"] == role and re.fullmatch(r"[a-zA-Z0-9._-]{1,128}", meta["version"]):
                version = meta["version"]
        except (ValueError, KeyError, TypeError, OSError, SystemExit):
            pass
        versions[version] = versions.get(version, 0) + 1
    return versions


def check_pending(role):
    versions = pending_versions(role)
    if versions:
        print("Pending uploads by original image version:", versions, flush=True)
        raise SystemExit("Finish pending uploads with the original image before upgrading")


def rotate(role, version, scheduled=False):
    check_mounts()
    parent = TARGET / ("scheduled-" + role)
    parent.mkdir(mode=0o700, exist_ok=True)
    with rotation_lock(parent):
        remove_abandoned(parent, role)
        if offsite.enabled() and pending_limit() and len(list(parent.glob("*Z/.pending-upload"))) >= pending_limit():
            raise SystemExit("Pending upload limit reached. Recover offsite storage before rotating.")
        now = datetime.now(timezone.utc)
        target = parent / now.strftime("%Y%m%dT%H%M%S%fZ")
        stage = Path(tempfile.mkdtemp(prefix=".partial-", dir=parent))
        try:
            snapshot("backup", role, version, stage)
            snapshot("backup verify", role, version, stage)
            (stage / ".scheduled").write_text(role)
            if offsite.enabled():
                (stage / ".pending-upload").write_text(role)
            stage.rename(target)
            write(parent / ".latest", target.name, durable=True)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
        print("Verified scheduled backup", target, flush=True)
        prune(parent, role, target)
    if offsite.enabled() and not scheduled:
        upload(role, version, target)


def prune(parent, role, target):
    managed = []
    for path in sorted(parent.iterdir(), reverse=True):
        if path.is_symlink() or not re.fullmatch(r"\d{8}T\d{12}Z", path.name) or not path.is_dir():
            continue
        if {p.name for p in path.iterdir()} != {".scheduled", role + ".json", role + ".tar"}:
            continue
        marker = path / ".scheduled"
        if not marker.is_symlink() and marker.read_text() == role:
            managed.append(path)
    # Always keep the just-verified copy, even after a clock correction.
    if target is None and (parent / ".latest").is_file() and not (parent / ".latest").is_symlink():
        target = parent / (parent / ".latest").read_text()
    protected = [target] if target in managed else []
    others = [path for path in managed if path != target]
    for path in others[schedule()[1] - len(protected):]:
        shutil.rmtree(path)


def upload(role, version, folder):
    pending = folder / ".pending-upload"
    if folder.is_symlink():
        raise SystemExit("Invalid pending upload")
    # Claim just this archive. Never hold the rotation lock during a network operation.
    try:
        stream = regular_file(pending)
    except FileNotFoundError:
        return  # A concurrent worker already completed this upload.
    with stream as marker:
        fcntl.flock(marker, fcntl.LOCK_EX)
        if not pending.exists():
            return
        if marker.read() != role or not os.path.samefile(pending, marker.fileno()):
            raise SystemExit("Invalid pending upload")
        snapshot("backup verify", role, version, folder)
        offsite.run(role, "push", folder)
        with rotation_lock(folder.parent, wait=True):
            if not os.path.samefile(pending, marker.fileno()):
                raise SystemExit("Pending marker changed during upload")
            pending.unlink()
            prune(folder.parent, role, None)


def uploader(role, version):
    # A slow repository must never block the local scheduler.
    parent = TARGET / ("scheduled-" + role)
    if not offsite.enabled():
        raise SystemExit("Offsite uploads are disabled")
    while True:
        failed = False
        for pending in sorted(parent.glob("*Z/.pending-upload")):
            try:
                if parent.is_symlink() or parent.stat().st_uid or parent.stat().st_mode & 0o077:
                    raise SystemExit("Invalid backup directory")
                upload(role, version, pending.parent)
            except (Exception, SystemExit) as exc:
                print(f"Offsite retry failed for {pending.parent.name}: {reason(exc)}", flush=True)
                failed = True
        time.sleep(900 if failed else 45)


def scheduler(root, role, version):
    when, _ = schedule()
    if not when:
        raise SystemExit("No backup time configured")
    parent = TARGET / ("scheduled-" + role)
    retry = 0
    waiting = False
    while True:
        now = datetime.now(timezone.utc)
        try:
            if (time.monotonic() >= retry and now.strftime("%H:%M") >= when
                    and not any(parent.glob(now.strftime("%Y%m%dT") + "*Z/.scheduled"))):
                if subprocess.run([root / "healthcheck"], capture_output=True).returncode:
                    if not waiting:
                        print("Scheduled backup is waiting for healthy services. Run matrixctl doctor if this persists.",
                              flush=True)
                    waiting = True
                else:
                    waiting = False
                    rotate(role, version, scheduled=True)
        except (Exception, SystemExit) as exc:
            print(f"Scheduled backup failed: {reason(exc).rstrip('.')}. Retrying in 15 minutes.", flush=True)
            retry = time.monotonic() + 900
        time.sleep(30)
