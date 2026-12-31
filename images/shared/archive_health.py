"""Read scheduled backup evidence without taking the writer lock or creating files."""
from datetime import datetime, timezone
import json
import os
import re
import tarfile

from settings import regular_file

NAME = re.compile(r"[0-9]{8}T[0-9]{12}Z")
INVALID = (OSError, KeyError, TypeError, ValueError, OverflowError, SystemExit, tarfile.TarError)


def pointer(parent):
    try:
        with regular_file(parent / ".latest") as stream:
            name = stream.read(24)
    except FileNotFoundError:
        return None
    if not NAME.fullmatch(name):
        raise ValueError
    return name


def inspect(folder, role, version, deep):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError
    with regular_file(folder / ".scheduled") as stream:
        if stream.read(32) != role:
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
    return stamp.timestamp(), meta["version"]


def latest(parent, role, version, deep=False):
    """Retry once if a writer swaps .latest while reading or prunes the chosen copy."""
    if parent.is_symlink():
        return None, ["Unexpected backup directory link"]
    for _ in range(2):
        name = None
        try:
            selected = pointer(parent)
            name = selected or next((p.name for p in sorted(parent.iterdir(), reverse=True)
                                     if NAME.fullmatch(p.name) and not p.is_symlink()
                                     and (p / ".scheduled").exists()), None)
            result = inspect(parent / name, role, version, deep) if name else None
            if pointer(parent) == selected:
                return result, []
        except INVALID:
            if not parent.exists():
                return None, []
    warnings = ["Invalid scheduled archive metadata or verification failure for " + (name or ".latest")]
    try:
        children = sorted(parent.iterdir(), reverse=True)
    except OSError:
        return None, warnings
    for other in children:
        if NAME.fullmatch(other.name) and other.name != name:
            try:
                inspect(other, role, version, deep)
            except INVALID:
                continue
            warnings.append(("Verified alternative " if deep else "Metadata-only alternative ") + other.name)
            break
    return None, warnings


def drill_date(target, role):
    try:
        with regular_file(target / (role + ".restore-drill")) as stream:
            stamp = datetime.fromisoformat(stream.read(64).strip())
        if stamp.tzinfo and stamp <= datetime.now(timezone.utc):
            return stamp
    except INVALID:
        pass
