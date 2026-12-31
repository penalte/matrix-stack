"""Import only to a new volume. The original databases and media are never modified."""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

import yaml

import database
from settings import prepare_secrets, regular_file, write
from snapshots import snapshot

DATA = Path("/data")
DUMPS = DATA / ".databases"
PENDING = DATA / ".import-pending"
LEGACY = Path("/legacy")
ROOT = Path(__file__).resolve().parent


def load():
    mode = PENDING.read_text()
    legacy = mode in ("synapse", "--dry-run", "--accept-warnings")
    database.load(DUMPS, ("synapse",) if legacy else database.DATABASES)
    if legacy:
        config = database.RUN / "mas.json"
        subprocess.run(["mas-cli", "database", "migrate", "-c", config], check=True)
        syn2mas(config, mode)


def syn2mas(config, mode):
    args = ["-c", config, "--synapse-config", database.RUN / "legacy.yaml"]
    result = subprocess.run(["mas-cli", "syn2mas", "check", *args])
    if result.returncode == 11:
        if mode not in ("--dry-run", "--accept-warnings"):
            raise SystemExit("MAS reported warnings. Review them and retry in a fresh destination.")
        print("MAS warnings above. Continuing with the requested migration mode.", flush=True)
    elif result.returncode:
        raise SystemExit(f"MAS migration check blocked import (exit {result.returncode})")
    flags = ["--dry-run"] if mode == "--dry-run" else []
    subprocess.run(["mas-cli", "syn2mas", "migrate", *flags, *args], check=True)


def restore_databases(legacy=False, mode="synapse"):
    from configure import database_bootstrap

    write(PENDING, mode if legacy else "suite", durable=True)
    database.RUN.mkdir(exist_ok=True)
    database.RUN.chmod(0o755)
    database.MARKER.unlink(missing_ok=True)
    database.OIDS.unlink(missing_ok=True)
    if not legacy and (DATA / "server-name").read_text().strip() != os.getenv("MATRIX_SERVER_NAME"):
        raise SystemExit("Supply the original MATRIX_SERVER_NAME for logical recovery")
    if database.external():
        if Path("/credentials").is_mount():
            for key in ("synapse-db", "mas-db", "db-ca.crt"):
                path = Path("/credentials") / key
                if path.exists():
                    with regular_file(path) as stream:
                        write(DATA / "secrets" / key, stream.read(), durable=True)
        database.prepare_ca()
        database.check_oids()
        load()
        database.check_oids(record=True)
        write(database.MARKER, database.identity() + "\n", durable=True)
    else:
        if not legacy:
            for role in database.DATABASES:
                write(DATA / "secrets" / (role + "-db"), secrets.token_hex(32), durable=True)
        database_bootstrap({role: database.secret(role + "-db") for role in database.DATABASES})
        subprocess.run(["bash", ROOT / "local-postgres", "import"], check=True)
    shutil.rmtree(DUMPS)
    if legacy and mode == "--dry-run":
        print("MAS dry run passed. Discard this scratch volume. It cannot start as a server.")
        return
    write(DATA / ".suite-initialized", "1\n", durable=True)
    (DATA / ".suite-bootstrap").unlink(missing_ok=True)
    PENDING.unlink()


def import_synapse(mode="synapse"):
    if (os.getpid() != 1 or not DATA.is_mount() or any(DATA.iterdir()) or not LEGACY.is_mount()
            or not os.statvfs(LEGACY).f_flag & os.ST_RDONLY or database.external()):
        raise SystemExit("Use a new empty /data volume, read-only /legacy and bundled PostgreSQL")
    with regular_file(LEGACY / "homeserver.yaml") as stream:
        old = yaml.safe_load(stream)
    if old["server_name"] != os.getenv("MATRIX_SERVER_NAME") or (old.get("matrix_authentication_service") or {}).get("enabled"):
        raise SystemExit("Expected the original server name and a Synapse installation without MAS")
    if not old.get("macaroon_secret_key") or not (LEGACY / "media").is_dir():
        raise SystemExit("Provide the original macaroon_secret_key and media directory")
    for item in LEGACY.rglob("*"):
        if item.is_symlink() or not (item.is_dir() or item.is_file()):
            raise SystemExit("Legacy import requires regular files and directories")
    if (old.get("password_config") or {}).get("pepper"):
        raise SystemExit("Peppered passwords require a manual MAS migration")
    (DATA / "config").mkdir()
    write(DATA / "config/mas.yaml", yaml.safe_dump({"passwords": {"schemes": [
        {"version": 1, "algorithm": "bcrypt"}, {"version": 2, "algorithm": "argon2id"},
    ]}}), mode=0o644, durable=True)
    prepare_secrets()
    write(DATA / "secrets/synapse-macaroon", old["macaroon_secret_key"], durable=True)
    database.RUN.mkdir(exist_ok=True)
    database.RUN.chmod(0o755)
    subprocess.run([sys.executable, ROOT / "configure.py"], check=True)
    generated = json.loads((database.RUN / "synapse.json").read_text())
    old["database"] = generated["database"]
    write(database.RUN / "legacy.yaml", yaml.safe_dump(old))
    home = DATA / "synapse"
    home.mkdir(exist_ok=True)
    shutil.copytree(LEGACY / "media", home / "media")
    with regular_file(LEGACY / "signing.key") as stream:
        write(home / "signing.key", stream.read(), "matrix-synapse")
    shutil.chown(home, "matrix-synapse", "matrix-synapse")
    for item in home.rglob("*"):
        shutil.chown(item, "matrix-synapse", "matrix-synapse")
    DUMPS.mkdir()
    shutil.copyfile(LEGACY / "synapse.dump", DUMPS / "synapse.dump")
    restore_databases(legacy=True, mode=mode)


def migrate(action, version):
    if action == "synapse":
        import_synapse()
    else:
        snapshot(action, "matrix-suite", version)
        if action in ("export", "offline"):
            snapshot("backup verify", "matrix-suite", version)


if __name__ == "__main__" and sys.argv[1:] == ["load"]:
    load()
