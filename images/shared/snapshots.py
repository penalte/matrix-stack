"""One private backup per external /backup mount. Restore only trusted archives."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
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
LOCK = Path("/run/matrix-backup.lock")
WORK_PREFIX = "matrix-backup-"
WORK_MARKER = ".matrix-database-work"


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
        raise SystemExit(f"Unsafe backup member {item.name!r}. Only directories and regular files are supported.")
    if item.mode & 0o4000 or (item.isreg() and item.mode & 0o2000):
        raise SystemExit(f"Unexpected privileged file {item.name!r} in backup")
    return item


@contextmanager
def workspace():
    """Yield a private temporary directory for the database copy.

    Every backup holds the lock shared while its directory exists. Getting it
    exclusively therefore proves that any directory still there was abandoned,
    for example when the container was killed.
    """
    with os.fdopen(os.open(LOCK, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass  # Another backup is running. Leave its directory alone.
        else:
            for path in Path(tempfile.gettempdir()).glob(WORK_PREFIX + "*"):
                marker = path / WORK_MARKER
                if (path.is_dir() and not path.is_symlink() and not path.is_mount()
                        and marker.is_file() and not marker.is_symlink() and marker.stat().st_uid == 0
                        and {p.name for p in path.iterdir()} <= {WORK_MARKER, "postgres"}):
                    shutil.rmtree(path)
                    print("Removed an abandoned temporary database copy", path, flush=True)
        fcntl.flock(lock, fcntl.LOCK_SH)
        with tempfile.TemporaryDirectory(prefix=WORK_PREFIX) as work:
            (Path(work) / WORK_MARKER).touch(mode=0o600)
            yield work


def create(archive, role, logical):
    with workspace() as work:
        database = Path(work) / "postgres"
        if logical:
            import database as postgres
            database.mkdir()
            postgres.dump(database)
        elif role == "matrix-suite":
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
                add(database, ".databases" if logical else "postgres")
            for path in sorted(DATA.iterdir()):
                if role != "matrix-suite" or path.name != "postgres":
                    add(path, path.name)


def snapshot(command, role, version, destination=TARGET):
    check_mounts()
    archive = destination / f"{role}.tar"
    manifest = archive.with_suffix(".json")
    offline = command == "offline"
    if offline:
        import database
        if (role != "matrix-suite" or os.getpid() != 1 or not database.external()
                or not os.statvfs(DATA).f_flag & os.ST_RDONLY or not database.MARKER.exists()
                or not (DATA / ".suite-initialized").exists()):
            raise SystemExit("Use a one-off Suite with a read-only initialized external /data")
        database.guard()
        database.RUN.mkdir(exist_ok=True)
        database.prepare_ca()
        database.validate()
        database.check_oids()
        before = database.idle_state()
    if command in ("backup", "export", "offline"):
        if manifest.exists() or archive.exists():
            raise SystemExit("Use a new backup directory for each snapshot")
        logical = role == "matrix-suite" and (command == "export" or bool(os.getenv("MATRIX_DB_HOST")))
        if (DATA / ".databases").exists() or (DATA / ".import-pending").exists():
            raise SystemExit("Cannot archive an incomplete migration")
        create(archive, role, logical)
        if offline and database.idle_state() != before:
            raise SystemExit("Database activity during offline export. Discard the incomplete archive.")
        metadata = {"offline": offline, "role": role, "version": version, "created": datetime.now(timezone.utc).isoformat(),
                    "logical": logical, "size": archive.stat().st_size, "sha256": checksum(archive)}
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
        if command in ("restore", "import"):
            if command == "import" and not metadata.get("logical"):
                raise SystemExit("Use migrate export to produce a portable database archive")
            if os.getpid() != 1 or any(DATA.iterdir()):
                raise SystemExit("Restore requires a one-off container and an empty /data volume")
            source.extractall(DATA, numeric_owner=True, filter=validate)
            if metadata.get("logical"):
                from migration import restore_databases
                restore_databases()
            elif role == "matrix-suite":
                subprocess.run([PG / "pg_verifybackup", DATA / "postgres"], check=True)
            print("Restored. Check external environment settings before starting.")
