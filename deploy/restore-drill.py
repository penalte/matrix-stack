"""Run a trusted local restore in an isolated Docker volume and date a successful boot."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["matrix-suite", "matrix-rtc"])
    parser.add_argument("image", help="original local image with matching version")
    parser.add_argument("archive", type=Path, help="directory containing the role tar and manifest")
    parser.add_argument("backup_root", type=Path, help="mounted backup root for the dated record")
    parser.add_argument("--env-file", type=Path, required=True, help="private copy of the original settings")
    args = parser.parse_args()
    if args.image.startswith("-") or not args.backup_root.is_dir() or not args.archive.is_dir():
        parser.error("supply a local image and existing backup directories")
    manifest = args.archive / (args.role + ".json")
    if not manifest.is_file() or manifest.is_symlink() or any(
            (args.archive / (role + ".json")).exists() for role in ("matrix-suite", "matrix-rtc") if role != args.role):
        parser.error("Use a single archive directory for the requested role")
    name = "matrix-drill-" + uuid.uuid4().hex
    common = ["--network", "none", "--pull=never", "--env-file", str(args.env_file), "-v", name + ":/data"]
    docker("volume", "create", name)
    try:
        docker("run", "--rm", *common, "-v", str(args.archive.resolve()) + ":/backup:ro",
               "--entrypoint", "matrixctl", args.image, "restore")
        docker("run", "-d", "--name", name, *common, "-e", "MATRIX_BACKUP_TIME=",
               "-e", "MATRIX_OFFSITE=false", args.image)
        for _ in range(120):
            state = docker("inspect", "-f", "{{.State.Status}} {{.State.Health.Status}}", name)
            if state == "running healthy":
                break
            if not state.startswith("running "):
                raise SystemExit("Restored role did not start in isolation")
            time.sleep(2)
        else:
            raise SystemExit("Restore drill readiness timeout")
        docker("exec", name, "matrixctl", "status")
        docker("exec", name, "matrixctl", "stats")
        if args.role == "matrix-suite":
            docker("exec", name, "matrixctl", "users", "list")
        else:
            docker("exec", name, "matrixctl", "calls", "--wait", "0")
        with tempfile.NamedTemporaryFile(dir=args.backup_root, mode="w", delete=False) as record:
            record.write(datetime.now(timezone.utc).isoformat() + "\n")
        os.replace(record.name, args.backup_root / (args.role + ".restore-drill"))
        print("Isolated restore, startup and service queries passed")
    finally:
        subprocess.run(["docker", "rm", "-fv", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        docker("volume", "rm", name)


if __name__ == "__main__":
    main()
