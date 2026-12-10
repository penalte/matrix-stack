import os
from pathlib import Path
import pwd

import yaml


CONFIG = Path("/data/config")
EFFECTIVE = CONFIG / "effective"


def write(path, content, user="root", mode=0o600):
    account = pwd.getpwnam(user)
    if isinstance(content, str):
        content = content.encode()
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.unlink(missing_ok=True)
    descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
    with os.fdopen(descriptor, "wb") as file:
        file.write(content)
        os.fchown(file.fileno(), account.pw_uid, account.pw_gid)
        os.fchmod(file.fileno(), mode)
    temporary.replace(path)


def seed(name, content):
    path = CONFIG / name
    if not path.exists():
        write(path, content, mode=0o644)
    return path


def merge(default, override):
    result = default.copy()
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = value
    return result


def redact(value):
    if isinstance(value, list):
        return [redact(item) for item in value]
    if not isinstance(value, dict):
        return value

    hidden = ("credential", "encryption", "key", "keys", "password", "secret", "secrets", "token")
    result = {}
    for key, item in value.items():
        field = str(key).lower()
        if field in hidden or field.endswith(("_credential", "_keys", "_password", "_secret", "_token")):
            result[key] = "[redacted]"
        elif isinstance(item, str) and item.startswith(("postgres://", "postgresql://")):
            result[key] = "[redacted database URL]"
        else:
            result[key] = redact(item)
    return result


def resolve(name, defaults):
    path = seed(name, "# Add service settings here. Restart the container to apply changes.\n{}\n")
    try:
        override = yaml.safe_load(path.read_text())
    except yaml.YAMLError as error:
        location = getattr(error, "problem_mark", None)
        line = f" at line {location.line + 1}" if location else ""
        raise SystemExit(f"Invalid YAML in {path}{line}") from None
    if override is None:
        override = {}
    if not isinstance(override, dict) or any(not isinstance(key, str) for key in override):
        raise SystemExit(f"{path} must contain a mapping with named settings")
    merged = merge(defaults, override)
    write(EFFECTIVE / name, yaml.safe_dump(redact(merged), sort_keys=False), mode=0o644)
    return merged


def render_native(name, source, replacements=None):
    override = CONFIG / name
    content = override.read_text() if override.is_file() else Path(source).read_text()
    for placeholder, value in (replacements or {}).items():
        content = content.replace(placeholder, value)
    write(EFFECTIVE / name, content, mode=0o644)
    return content
