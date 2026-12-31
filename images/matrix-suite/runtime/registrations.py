"""Stage private registrations for Synapse without granting bridges access to /run."""
import json
import os
from pathlib import Path

import yaml

from settings import directory, regular_file, write


def configure_registrations(config, runtime, rtc):
    folder = Path("/data/appservices")
    directory(folder, 0o700)
    os.chown(folder, 0, 0, follow_symlinks=False)
    folder.chmod(0o700)
    manual = config.get("app_service_config_files", [])
    if not isinstance(manual, list) or not all(isinstance(s, str) and s for s in manual):
        raise SystemExit("app_service_config_files must be a list of paths")
    paths = dict.fromkeys(manual)
    if rtc:
        paths[str(runtime / "rtc-registration.json")] = None
    ids = set()
    if rtc:
        ids.add(json.loads((runtime / "rtc-registration.json").read_text())["id"])
    automatic = sorted(folder.glob("*.yaml"))
    for name in paths:
        path = Path(name)
        if path in automatic or path == runtime / "rtc-registration.json" or not path.is_file():
            continue
        try:
            with regular_file(path) as stream:
                identifier = yaml.safe_load(stream)["id"]
            if identifier in ids:
                raise SystemExit("Duplicate application service ID in manual registrations")
            ids.add(identifier)
        except (KeyError, TypeError, ValueError, yaml.YAMLError):
            raise SystemExit("Invalid manual registration") from None
    for path in automatic:
        try:
            with regular_file(path) as stream:
                item = yaml.safe_load(stream)
            if not isinstance(item, dict) or not isinstance(item.get("namespaces"), dict):
                raise ValueError
            for key in ("id", "as_token", "hs_token", "sender_localpart"):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    raise ValueError
            if item["url"] is not None and not isinstance(item["url"], str):
                raise ValueError
            content = json.dumps(item)
        except (KeyError, ValueError, UnicodeError, TypeError, yaml.YAMLError):
            raise SystemExit(f"Invalid application service registration in {path}") from None
        if item["id"] in ids:
            raise SystemExit(f"Duplicate application service ID in {path}")
        ids.add(item["id"])
        target = runtime / f"bridge-{len(ids)}.json"
        write(target, content, "matrix-synapse")
        paths.pop(str(path), None)
        paths[str(target)] = None
    if paths:
        config["app_service_config_files"] = list(paths)
    for stale in runtime.glob("bridge-*.json"):
        if str(stale) not in paths:
            stale.unlink()
