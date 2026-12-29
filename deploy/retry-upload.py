"""Retry one scheduled archive with its original image and mounted repository."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    os.umask(0o077)
    root = Path("/backup")
    if os.getpid() != 1 or not root.is_mount():
        raise SystemExit("Run in a one-off container with a scheduled archive mounted at /backup")
    image, = [p for p in (Path("/opt/matrix-suite"), Path("/opt/matrix-rtc")) if p.is_dir()]
    role = image.name
    version = (image / "version").read_text().strip()
    for name in (".scheduled", ".pending-upload", role + ".json", role + ".tar"):
        path = root / name
        if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
            raise SystemExit("Expected a complete pending scheduled backup")
    pending = root / ".pending-upload"
    with pending.open() as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        meta = json.loads((root / (role + ".json")).read_text())
        if ((meta["role"], meta["version"]) != (role, version)
                or stream.read() != role or (root / ".scheduled").read_text() != role):
            raise SystemExit("Use the original role and release for this scheduled archive")
        # The original CLI verifies the checksum and archive members before restic.
        subprocess.run(["matrixctl", "offsite", "push"], check=True)
        if not os.path.samefile(pending, stream.fileno()):
            raise SystemExit("Pending marker changed. Check the repository before retrying.")
        pending.unlink()
        print("Upload complete. Local archive retained.")


if __name__ == "__main__":
    main()
