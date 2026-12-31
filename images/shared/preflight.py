"""Validate a candidate against an existing read-only volume in a disposable container."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

from settings import regular_file, write

SOURCE = Path("/source")
DATA = Path("/data")
STOCK = Path("/usr/local/share/mas-cli/templates")
INVENTORY = Path("config-effective/mas-template-hashes.json")


def hashes(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file() and not p.is_symlink()}


def classify(previous, stock, local):
    for name in sorted(previous.keys() | stock.keys() | local.keys()):
        old, new, custom = previous.get(name), stock.get(name), local.get(name)
        if new is None:
            label = "Retired upstream" if old else "Local addition"
        elif custom is None:
            label = "Missing upstream template"
        elif custom == new:
            label = "Matches upstream"
        elif not old:
            label = "Custom, no baseline"
        elif custom == old:
            label = "Upstream only"
        elif new == old:
            label = "Local edit"
        else:
            label = "Conflicting edits"
        yield name, label


def templates(config, check, strict=False):
    conflicts = False
    path = Path(config["templates"]["path"])
    stock = hashes(STOCK)
    if path != STOCK:
        local = hashes(path)
        previous = {}
        inventory = (SOURCE if SOURCE.is_mount() else DATA) / INVENTORY
        if inventory.resolve() == inventory and inventory.is_file():
            with regular_file(inventory) as stream:
                previous = json.load(stream)
        for filename, label in classify(previous, stock, local):
            print(label, json.dumps(filename))
            conflicts |= label in ("Conflicting edits", "Missing upstream template")
    check(["runuser", "-u", "matrix-mas", "--", "mas-cli", "templates", "check",
           "-c", "/run/matrix-suite/mas.json", "--stabilise"], "MAS template rendering")
    if strict and conflicts:
        raise SystemExit("Review MAS template conflicts before upgrading")


def save_inventory():
    write(DATA / INVENTORY, json.dumps(hashes(STOCK), sort_keys=True))


def copy_item(relative):
    src = SOURCE / relative
    dst = DATA / relative
    if src == SOURCE or not src.is_relative_to(SOURCE) or ".." in src.parts or src.resolve() != src:
        raise SystemExit(f"Preflight requires a regular path: {relative}")
    if not src.exists() or dst.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
    if src.is_dir():
        dst.mkdir()
        for item in src.iterdir():
            copy_item(item.relative_to(SOURCE))
    elif src.is_file():
        shutil.copyfile(src, dst)
    else:
        raise SystemExit(f"Unsupported special file: {relative}")
    info = src.stat()
    os.chown(dst, info.st_uid, info.st_gid)
    shutil.copymode(src, dst)


def stage(root, run, check):
    mounts = {row.split()[1]: row.split()[2:4] for row in Path("/proc/mounts").read_text().splitlines()}
    if (os.getpid() != 1 or "/source" not in mounts or "ro" not in mounts["/source"][1].split(",")
            or mounts.get("/data", [""])[0] != "tmpfs" or any(DATA.iterdir())):
        raise SystemExit("Use a one-off container with a read-only /source and empty --tmpfs /data")
    suite = root.name == "matrix-suite"
    run.mkdir(exist_ok=True, mode=0o755)
    run.chmod(0o755)
    if suite:
        copy_item(".external-postgres")
        copy_item(".import-pending")
        copy_item("postgres/PG_VERSION")
        version = DATA / "postgres/PG_VERSION"
        if not (DATA / ".external-postgres").exists() and (not version.exists() or version.read_text().strip() != "17"):
            raise SystemExit("Expected an existing PostgreSQL 17 installation. Check the source volume.")
        for item in ("server-name", "postgres/global/pg_control", "synapse/signing.key",
                     ".suite-initialized", ".rtc-registered", "appservices", "branding"):
            copy_item(item)
        if (DATA / "synapse").exists():
            shutil.chown(DATA / "synapse", "matrix-synapse", "matrix-synapse")
            (DATA / "synapse").chmod(0o700)
        if not (DATA / "server-name").exists():
            raise SystemExit("Missing server-name on the source volume")
    else:
        copy_item(".rtc-initialized")
        if not (SOURCE / "secrets/livekit-api").is_file():
            raise SystemExit("Expected an initialized RTC volume")
    for item in ("config", "config-admin", "secrets"):
        copy_item(item)
    check([sys.executable, root / "configure.py"], "Candidate configuration and persisted keys")
    if suite:
        with (run / "mas.json").open() as stream:
            config = json.load(stream)
        for key in ("path", "assets_manifest", "translations_path"):
            path = Path(config["templates"][key])
            if path.is_relative_to(DATA) and path != DATA:
                copy_item(path.relative_to(DATA))
        with (run / "synapse.json").open() as stream:
            synapse = json.load(stream)
        for name in [synapse.get("log_config"), *synapse.get("app_service_config_files", [])]:
            if name and Path(name).is_relative_to(DATA):
                copy_item(Path(name).relative_to(DATA))
    for candidate in sorted((DATA / "config-effective").iterdir()):
        old = SOURCE / "config-effective" / candidate.name
        if not old.exists():
            print("New preview:", candidate.name)
        elif old.resolve() == old and old.is_file() and old.read_bytes() != candidate.read_bytes():
            print("Changed preview:", candidate.name)
