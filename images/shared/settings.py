"""Editable overrides, generated previews and secret files on the /data volume.

Each image seeds YAML overrides in /data/config, merges them over its defaults,
and writes a redacted preview of the result to /data/config-effective. Secrets
live in /data/secrets, which only root can read. Native nginx and supervisord
overrides live in the root-only /data/config-admin.
"""

from dataclasses import dataclass
import os
from pathlib import Path
import pwd
import re
import stat
import tempfile

import yaml


CONFIG = Path("/data/config")
EFFECTIVE = Path("/data/config-effective")
ADMIN_CONFIG = Path("/data/config-admin")
SECRETS = Path("/data/secrets")
OVERRIDE_SECRETS = SECRETS / "overrides"
# Browser settings are public, so they cannot reference secret files.
PUBLIC_OVERRIDES = ("support.yaml", "element-web.yaml", "sable.yaml", "element-admin.yaml", "ketesa.yaml")

# Editable files seeded during this start, and the directories the operator
# edits. PUID and PGID apply to these.
_seeded = []
_editable_directories = []


def directory(path, mode):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise SystemExit(f"{path} must be a directory on the data volume")
    if not path.exists():
        path.mkdir(mode=mode)
        path.chmod(mode)


def editable_directory(path):
    """Create a directory on the data volume that the operator fills, such as /data/config."""
    directory(path, 0o755)
    if path not in _editable_directories:
        _editable_directories.append(path)
    return path


def prepare_config():
    editable_directory(CONFIG)
    directory(EFFECTIVE, 0o755)
    directory(ADMIN_CONFIG, 0o700)
    os.chown(EFFECTIVE, 0, 0, follow_symlinks=False)
    EFFECTIVE.chmod(0o755)
    os.chown(ADMIN_CONFIG, 0, 0, follow_symlinks=False)
    ADMIN_CONFIG.chmod(0o700)

    uid, gid = (os.getenv(variable, "") for variable in ("PUID", "PGID"))
    if not uid and not gid:
        return None
    if any(not re.fullmatch(r"[0-9]{1,10}", value) or int(value) >= 2**32 - 1
           for value in (uid, gid)):
        raise SystemExit("Set PUID and PGID together to valid numeric IDs, or leave both empty")
    return int(uid), int(gid)


def prepare_secrets():
    directory(SECRETS, 0o700)
    os.chown(SECRETS, 0, 0, follow_symlinks=False)
    SECRETS.chmod(0o700)


def secret(name, generate=None, missing=None):
    """Return the trimmed contents of /data/secrets/<name>.

    With generate, a missing secret is created on first start. Otherwise the
    start stops with the missing message, which should say where to get it.
    """
    path = SECRETS / name
    if generate and not path.exists() and not path.is_symlink():
        write(path, generate(), durable=True)
    try:
        with regular_file(path) as file:
            if value := file.read().strip():
                return value
    except FileNotFoundError:
        pass
    raise SystemExit(missing or f"Provide or restore the nonempty secret in {path}")


def apply_config_owner(owner):
    if owner is None:
        return
    for path in _seeded:
        with regular_file(path) as file:
            os.fchown(file.fileno(), *owner)
            os.fchmod(file.fileno(), 0o664)
    for path in _editable_directories:
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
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
    details = os.fstat(descriptor)
    if not stat.S_ISREG(details.st_mode) or details.st_nlink != 1:
        file.close()
        raise SystemExit(f"{path} must be a regular file with no hard links")
    return file


def write(path, content, user="root", mode=0o600, durable=False):
    account = pwd.getpwnam(user)
    if isinstance(content, str):
        content = content.encode()
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(content)
            os.fchown(file.fileno(), account.pw_uid, account.pw_gid)
            os.fchmod(file.fileno(), mode)
            if durable:
                file.flush()
                os.fsync(file.fileno())
        temporary.replace(path)
        if durable:
            directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)


def seed(name):
    path = CONFIG / name
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise SystemExit(f"{path} must be a regular file")
    if not path.exists():
        examples = Path(__file__).with_name("examples")
        # Matrix Suite ships commented examples. Matrix RTC uses a minimal override.
        content = ((examples / name).read_text() if examples.is_dir() else
                   "# Add service settings here. Restart the container to apply changes.\n{}\n")
        write(path, content, mode=0o644)
    if path not in _seeded:
        _seeded.append(path)
    return path


def remove_previews(*names):
    """Delete previews of settings that this start no longer generates."""
    for name in names:
        (EFFECTIVE / name).unlink(missing_ok=True)


def merge(default, override):
    result = default.copy()
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        elif isinstance(value, list) and isinstance(result.get(key), list):
            result[key] = merge_list(result[key], value)
        else:
            result[key] = value
    return result


def item_id(item):
    return item.get("id") if isinstance(item, dict) else None


def merge_list(default, override):
    """Merge a list whose default items carry an id, such as MAS providers; replace any other list.

    An override item with the id of a default item merges into it, and any other item is added.
    Default items the override does not name are kept.
    """
    if not any(item_id(item) is not None for item in default):
        return override
    named = {item_id(item): item for item in override if item_id(item) is not None}
    result = [merge(item, named.pop(item_id(item))) if item_id(item) in named else item for item in default]
    return result + [item for item in override if item_id(item) is None or item_id(item) in named]


def redact(value):
    if isinstance(value, SecretReference):
        return "[redacted file reference]"
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        if value.lower().startswith(("postgres://", "postgresql://", "redis://", "rediss://")):
            return "[redacted database URL]"
        if re.search(r"[a-zA-Z][a-zA-Z0-9+.-]*://[^/?#\s]*@", value):
            return "[redacted URL]"
    if not isinstance(value, dict):
        return value

    hidden = (
        "credential", "credentials", "encryption", "key", "keys", "pass", "password",
        "private_key", "secret", "access_key_id", "secret_access_key", "secret_key", "secrets", "token",
    )
    result = {}
    for key, item in value.items():
        field = str(key).lower()
        if isinstance(item, SecretReference):
            result[key] = redact(item)
        elif (field in hidden
            or field.endswith(("_credential", "_credentials", "_keys", "_pass", "_password", "_secret", "_token"))
            or field.endswith(("_secret_key", "_private_key", "_secret_access_key"))
            or (field in ("authorization", "proxy_authorization") and isinstance(item, str))):
            result[key] = "[redacted]"
        else:
            result[key] = redact(item)
    return result


@dataclass(frozen=True)
class SecretReference:
    filename: str


class OverrideLoader(yaml.SafeLoader):
    pass


def secret_reference(loader, node):
    filename = loader.construct_scalar(node)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,100}", filename):
        raise yaml.constructor.ConstructorError(None, None, "A !secret value must be a filename", node.start_mark)
    return SecretReference(filename)


OverrideLoader.add_constructor("!secret", secret_reference)


def resolve_value(name, value, allow_secrets):
    if isinstance(value, list):
        return [resolve_value(name, item, allow_secrets) for item in value]
    if isinstance(value, dict):
        return {key: resolve_value(name, item, allow_secrets) for key, item in value.items()}
    if not isinstance(value, SecretReference):
        return value
    if not allow_secrets:
        raise SystemExit(f"!secret is unavailable in public browser configuration ({name})")
    directory = OVERRIDE_SECRETS / Path(name).stem
    if any(path.is_symlink() for path in (OVERRIDE_SECRETS.parent, OVERRIDE_SECRETS, directory)):
        raise SystemExit(f"Use regular directories for override secrets in {directory}")
    path = directory / value.filename
    try:
        with regular_file(path) as file:
            details = os.fstat(file.fileno())
            if details.st_uid != 0 or details.st_mode & 0o077:
                raise SystemExit(f"Override secret {path} must be root-owned with mode 0600 or stricter")
            return file.read().rstrip("\r\n")
    except FileNotFoundError:
        raise SystemExit(f"Override secret {path} is missing") from None


RESOLVED = {}


def resolve(name, defaults, *, locked=(), forbidden=(), finalize=None):
    """Validate managed settings before publishing the merged preview.

    A tuple path descends into a mapping without splitting literal dotted keys.
    """
    path = seed(name)
    try:
        with regular_file(path) as file:
            override = yaml.load(file, Loader=OverrideLoader)
    except yaml.YAMLError as error:
        location = getattr(error, "problem_mark", None)
        line = f" at line {location.line + 1}" if location else ""
        problem = getattr(error, "problem", None)
        detail = f": {problem}" if problem else ""
        raise SystemExit(f"Invalid YAML in {path}{line}{detail}") from None
    if override is None:
        override = {}
    if not isinstance(override, dict) or any(not isinstance(key, str) for key in override):
        raise SystemExit(f"{path} must contain a mapping with named settings")
    merged = merge(defaults, override)
    if finalize:
        finalize(merged)
    resolved = resolve_value(name, merged, name not in PUBLIC_OVERRIDES)
    for key in forbidden:
        if key in override:
            raise SystemExit(f"Remove {key} from {path}. Matrix Stack manages this setting")
    for field in locked:
        keys = (field,) if isinstance(field, str) else field
        expected, actual = defaults, resolved
        for key in keys:
            expected = expected[key]
            actual = actual.get(key) if isinstance(actual, dict) else None
        # YAML false and 0 compare equal in Python but have different JSON types.
        if type(actual) is not type(expected) or actual != expected:
            raise SystemExit(f"Remove {'.'.join(keys)} from {path}. It conflicts with the generated setting")
    write(EFFECTIVE / name, yaml.safe_dump(redact(merged), sort_keys=False),
          mode=0o644 if name in PUBLIC_OVERRIDES else 0o600)
    RESOLVED[name] = defaults, override, resolved
    return resolved


def administrator_override(name):
    path = ADMIN_CONFIG / name
    try:
        with regular_file(path) as file:
            details = os.fstat(file.fileno())
            if details.st_uid != 0 or details.st_mode & 0o022:
                raise SystemExit(f"Make {path} a root-owned regular file with mode 0644 or stricter")
            return file.read()
    except FileNotFoundError:
        return None


def render_native(name, source, replacements=None):
    """Return the administrator's override of a native file, or the bundled source."""
    override = administrator_override(name)
    bundled = Path(source).read_text()
    if name == "nginx.conf":
        write(EFFECTIVE / "nginx.conf.template", bundled, mode=0o644)
        if override is not None:
            for token in ("@TRUST@", "@SCHEME@", "@ADMIN_UI@", "@WEB_CLIENT@"):
                # Older full templates hard-code Element and work with the default.
                required = int(token in bundled)
                if token == "@WEB_CLIENT@":
                    required = bundled.count(token) if replacements.get(token) == "sable" else 0
                if override.count(token) < required:
                    raise SystemExit(f"Restore {token} in {ADMIN_CONFIG / name} using "
                                     f"{EFFECTIVE / 'nginx.conf.template'} to keep environment settings active")
    content = bundled if override is None else override
    for placeholder, value in (replacements or {}).items():
        content = content.replace(placeholder, value)
    if name == "supervisord.conf":
        from maintenance import supervisor_config
        if "/matrix-suite/" in str(source) and os.getenv("MATRIX_DB_HOST"):
            content = re.sub(r"(?ms)^\[program:postgres\]\s*.*?(?=^\[|\Z)", "", content)
        if "/matrix-rtc/" in str(source):
            drain = os.getenv("MATRIX_RTC_DRAIN_SECONDS") or "0"
            if not drain.isdecimal() or not 0 <= int(drain) <= 3600:
                raise SystemExit("Set MATRIX_RTC_DRAIN_SECONDS between 0 and 3600")
            if int(drain):
                if override is not None:
                    raise SystemExit("Configure stopwaitsecs and priority in your custom supervisord.conf instead")
                content = content.replace("priority=10\n", f"priority=40\nstopwaitsecs={int(drain)}\n")
        content = supervisor_config(content)
    write(EFFECTIVE / name, content, mode=0o644 if override is None else 0o600)
    return content


def require_persisted(*paths):
    for path in paths:
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise SystemExit(f"Missing or invalid {path} on existing installation. "
                             "Restore the matching backup before restarting.")
