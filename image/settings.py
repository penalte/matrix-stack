import os
from pathlib import Path
import pwd
import re
import stat

import yaml


CONFIG = Path("/data/config")
EFFECTIVE = CONFIG / "effective"
ADMIN_CONFIG = Path("/data/config-admin")
EDITABLE_OVERRIDES = (
    "synapse.yaml", "mas.yaml", "livekit.yaml", "rtc-auth.yaml", "rtc-registration.yaml",
    "element-web.yaml", "element-admin.yaml", "postgresql.conf",
)


def directory(path, mode):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise SystemExit(f"{path} must be a directory on the data volume")
    if not path.exists():
        path.mkdir(mode=mode)
        path.chmod(mode)


def prepare_config():
    directory(CONFIG, 0o755)
    directory(EFFECTIVE, 0o755)
    directory(ADMIN_CONFIG, 0o700)
    os.chown(ADMIN_CONFIG, 0, 0, follow_symlinks=False)
    ADMIN_CONFIG.chmod(0o700)

    uid, gid = (os.getenv(variable, "") for variable in ("PUID", "PGID"))
    if not uid and not gid:
        return None
    if any(not re.fullmatch(r"[0-9]{1,10}", value) or int(value) >= 2**32 - 1
           for value in (uid, gid)):
        raise SystemExit("Set PUID and PGID together to valid numeric IDs, or leave both empty")
    return int(uid), int(gid)


def apply_config_owner(owner):
    if owner is None:
        return
    for path in (CONFIG / name for name in EDITABLE_OVERRIDES):
        with regular_file(path) as file:
            os.fchown(file.fileno(), *owner)
            os.fchmod(file.fileno(), 0o664)
    descriptor = os.open(CONFIG, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchown(descriptor, *owner)
        os.fchmod(descriptor, 0o2775)
    finally:
        os.close(descriptor)


def regular_file(path):
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise
    except OSError:
        raise SystemExit(f"Cannot open the configuration file {path}") from None
    file = os.fdopen(descriptor)
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        file.close()
        raise SystemExit(f"{path} must be a regular file")
    return file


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
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise SystemExit(f"{path} must be a regular file")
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
        with regular_file(path) as file:
            override = yaml.safe_load(file)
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


def administrator_override(name):
    # Older installs could put these files directly in config/. Only accept
    # files that an administrator still owns and that are writable by root alone.
    for path in (ADMIN_CONFIG / name, CONFIG / name):
        try:
            file = regular_file(path)
        except FileNotFoundError:
            continue
        with file:
            details = os.fstat(file.fileno())
            if details.st_uid != 0 or details.st_mode & 0o022:
                raise SystemExit(f"Make {path} a root-owned regular file with mode 0644 or stricter")
            return file.read()
    return None


def render_native(name, source, replacements=None):
    override = administrator_override(name)
    content = Path(source).read_text() if override is None else override
    for placeholder, value in (replacements or {}).items():
        content = content.replace(placeholder, value)
    write(EFFECTIVE / name, content, mode=0o644 if override is None else 0o600)
    return content
