"""Restic repository credentials live outside the data and backup trees."""
import os
from pathlib import Path
import re
import subprocess

from settings import regular_file

CONFIG = Path("/offsite")


def read(name):
    with regular_file(CONFIG / name) as stream:
        info = os.fstat(stream.fileno())
        if info.st_uid or info.st_mode & 0o077:
            raise SystemExit(f"/offsite/{name} must be root-owned and private")
        value = stream.read().strip()
    if not value:
        raise SystemExit(f"Empty /offsite/{name}")
    return value


def enabled():
    flag = os.getenv("MATRIX_OFFSITE") or "false"
    if flag not in ("true", "false"):
        raise SystemExit("MATRIX_OFFSITE must be true or false")
    return flag == "true"


def run(role, action, directory=Path("/backup"), identifier=None):
    if not CONFIG.is_mount():
        raise SystemExit("Mount private restic settings at /offsite")
    repo = read("repository")
    if not repo.startswith(("s3:https://", "rest:https://")) and repo != "/repository":
        raise SystemExit("Expected an HTTPS S3 or REST repository, or mounted /repository")
    if repo == "/repository" and not Path(repo).is_mount():
        raise SystemExit("Mount the repository separately")
    read("password")
    env = {"PATH": os.environ["PATH"], "RESTIC_REPOSITORY_FILE": "/offsite/repository",
           "RESTIC_PASSWORD_FILE": "/offsite/password", "AWS_EC2_METADATA_DISABLED": "true"}
    if repo.startswith("s3:"):
        env["AWS_ACCESS_KEY_ID"] = read("access-key")
        env["AWS_SECRET_ACCESS_KEY"] = read("secret-key")
        if (CONFIG / "region").exists():
            env["AWS_DEFAULT_REGION"] = read("region")
    if (CONFIG / "ca.crt").exists():
        env["RESTIC_CACERT"] = "/offsite/ca.crt"
    if action in ("push", "fetch"):
        if not Path("/backup").is_mount() or not directory.is_dir():
            raise SystemExit("Mount /backup")
        if repo == "/repository" and Path(repo).samefile("/backup"):
            raise SystemExit("Separate the repository and backup directories")
    tag = ["--tag", role]
    if action == "push":
        if not (directory / (role + ".tar")).is_file():
            raise SystemExit("Create a verified backup before pushing")
        args = ["backup", "--host", role, *tag, role + ".tar", role + ".json"]
    elif action == "fetch":
        if os.getpid() != 1 or any(directory.iterdir()) or not re.fullmatch("[0-9a-f]{8,64}", identifier or ""):
            raise SystemExit("Use a one-off container, snapshot ID and empty /backup")
        import json
        snapshots = json.loads(subprocess.check_output(
            ["restic", "--no-cache", "snapshots", "--json", *tag], env=env, cwd="/"))
        matching = [item["id"] for item in snapshots if item["id"].startswith(identifier)]
        if len(matching) != 1:
            raise SystemExit("Expected one matching snapshot for this image role")
        args = ["restore", matching[0], "--target", str(directory), "--verify"]
    elif action == "list":
        args = ["snapshots", *tag]
    elif action == "check":
        args = ["check", "--read-data"]
    elif action == "init":
        args = ["init"]
    else:
        raise SystemExit("Use offsite init, push, list, check or fetch ID")
    subprocess.run(["restic", "--no-cache", *args], env=env, cwd=directory if action == "push" else "/",
                   check=True)
