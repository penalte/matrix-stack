"""One private backup per external /backup mount. Restore only trusted archives."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

DATA = Path("/data")
TARGET = Path("/backup")
PG = Path("/usr/lib/postgresql/17/bin")


def check_mounts():
    # A host subdirectory of /data bound again at /backup would recursively
    # include the archive being written, even though both are mount points.
    mounts = {}
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        device, root, target = line.split()[2:5]
        if target in ("/data", "/backup"):
            mounts[target] = (device, Path(root))
    if len(mounts) != 2 or TARGET.samefile(DATA):
        raise SystemExit("Mount separate volumes at /backup and /data")
    dev, source = mounts["/data"]
    other, destination = mounts["/backup"]
    if dev == other and (destination.is_relative_to(source) or source.is_relative_to(destination)):
        raise SystemExit("Backup and data directories must not overlap")


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate(item, destination):
    if not (item.isdir() or item.isreg()) or item.name.startswith("/") or ".." in Path(item.name).parts:
        raise SystemExit("Unsafe backup member. Only directories and regular files are supported.")
    if item.mode & 0o4000 or (item.isreg() and item.mode & 0o2000):
        raise SystemExit("Unexpected privileged file in backup")
    return item


def create(archive, role):
    with tempfile.TemporaryDirectory() as work:
        database = Path(work) / "postgres"
        if role == "matrix-suite":
            shutil.chown(work, "postgres", "postgres")
            subprocess.run(["runuser", "-u", "postgres", "--", PG / "pg_basebackup",
                            "-h", "/run/postgresql", "-D", database, "-X", "stream",
                            "--checkpoint=fast", "--manifest-checksums=SHA256"], check=True)
            subprocess.run(["runuser", "-u", "postgres", "--", PG / "pg_verifybackup", database],
                           check=True)
        with tarfile.open(archive, "x", dereference=False) as out:
            def add(path, name):
                out.add(path, arcname=name, filter=lambda item: validate(item, DATA))
            if role == "matrix-suite":
                add(database, "postgres")
            for path in sorted(DATA.iterdir()):
                if role != "matrix-suite" or path.name != "postgres":
                    add(path, path.name)


def snapshot(command, role, version, destination=TARGET):
    check_mounts()
    archive = destination / f"{role}.tar"
    manifest = archive.with_suffix(".json")
    if command == "backup":
        if manifest.exists() or archive.exists():
            raise SystemExit("Use a new backup directory for each snapshot")
        create(archive, role)
        metadata = {"role": role, "version": version, "created": datetime.now(timezone.utc).isoformat(),
                    "sha256": checksum(archive)}
        with manifest.open("x") as stream:
            json.dump(metadata, stream)
        print(f"Created {archive} and {manifest}")
        return
    metadata = json.loads(manifest.read_text())
    if (metadata["role"], metadata["version"]) != (role, version):
        raise SystemExit("Use the original role and image version to verify or restore")
    if checksum(archive) != metadata["sha256"]:
        raise SystemExit("Backup checksum mismatch")
    with tarfile.open(archive, "r:") as source:
        for member in source:
            validate(member, DATA)
        print("Verified", role, version, metadata["created"])
        if command == "restore":
            if os.getpid() != 1 or any(DATA.iterdir()):
                raise SystemExit("Restore requires a one-off container and an empty /data volume")
            source.extractall(DATA, numeric_owner=True, filter=validate)
            if role == "matrix-suite":
                subprocess.run([PG / "pg_verifybackup", DATA / "postgres"], check=True)
            print("Restored. Check external environment settings before starting.")
