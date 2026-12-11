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
import sys
import tempfile

import yaml


CONFIG = Path("/data/config")
EFFECTIVE = Path("/data/config-effective")
ADMIN_CONFIG = Path("/data/config-admin")
SECRETS = Path("/data/secrets")
OVERRIDE_SECRETS = SECRETS / "overrides"
# Browser settings are public, so they cannot reference secret files.
PUBLIC_OVERRIDES = ("element-web.yaml", "element-admin.yaml")
# Images before Matrix Suite 0.1.0 wrote previews to config/effective/.
LEGACY_PREVIEWS = CONFIG / "effective"
LEGACY_PREVIEW_NAMES = tuple(
    name + suffix
    for name in (
        "synapse.yaml", "mas.yaml", "livekit.yaml", "rtc-auth.yaml", "rtc-registration.yaml",
        "element-web.yaml", "element-admin.yaml", "nginx.conf", "nginx-extra.conf", "supervisord.conf",
    )
    for suffix in ("", ".tmp")
)

# Editable files seeded during this start. PUID and PGID apply to these.
_seeded = []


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
    os.chown(EFFECTIVE, 0, 0, follow_symlinks=False)
    EFFECTIVE.chmod(0o755)
    os.chown(ADMIN_CONFIG, 0, 0, follow_symlinks=False)
    ADMIN_CONFIG.chmod(0o700)
    remove_legacy_previews()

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


def remove_legacy_previews():
    # Earlier images wrote previews to config/effective/. Remove only those
    # generated names through directory descriptors, so a renamed or replaced
    # entry in the editable directory is never followed.
    notice = f"Remove the obsolete {LEGACY_PREVIEWS}. Previews are now in {EFFECTIVE}."
    try:
        parent = os.open(CONFIG, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return
    try:
        try:
            previews = os.open(LEGACY_PREVIEWS.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                               dir_fd=parent)
        except FileNotFoundError:
            return
        except OSError:
            print(notice, file=sys.stderr)
            return
        try:
            for name in LEGACY_PREVIEW_NAMES:
                try:
                    os.unlink(name, dir_fd=previews)
                except (FileNotFoundError, IsADirectoryError, PermissionError):
                    pass
        finally:
            os.close(previews)
        try:
            os.rmdir(LEGACY_PREVIEWS.name, dir_fd=parent)
        except FileNotFoundError:
            pass
        except OSError:
            print(notice, file=sys.stderr)
    finally:
        os.close(parent)


def apply_config_owner(owner):
    if owner is None:
        return
    for path in _seeded:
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


def seed(name, content):
    path = CONFIG / name
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise SystemExit(f"{path} must be a regular file")
    if not path.exists():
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
        else:
            result[key] = value
    return result


def redact(value):
    if isinstance(value, SecretReference):
        return "[redacted file reference]"
    if isinstance(value, list):
        return [redact(item) for item in value]
    if not isinstance(value, dict):
        return value

    hidden = (
        "credential", "credentials", "encryption", "key", "keys", "pass", "password",
        "private_key", "secret", "secret_access_key", "secret_key", "secrets", "token",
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
        elif isinstance(item, str) and item.startswith(("postgres://", "postgresql://")):
            result[key] = "[redacted database URL]"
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


def resolve(name, defaults):
    path = seed(name, "# Add service settings here. Restart the container to apply changes.\n{}\n")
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
    resolved = resolve_value(name, merged, name not in PUBLIC_OVERRIDES)
    write(EFFECTIVE / name, yaml.safe_dump(redact(merged), sort_keys=False), mode=0o644)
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
    override = administrator_override(name)
    legacy = CONFIG / name
    if override is None and (legacy.exists() or legacy.is_symlink()):
        # Older images generated this default file in the editable directory.
        if name != "nginx-extra.conf":
            raise SystemExit(f"Review {legacy} and move your administrator override to {ADMIN_CONFIG / name}")
        with regular_file(legacy) as file:
            if file.read() != Path(source).read_text():
                raise SystemExit(f"Review {legacy} and move your administrator override to {ADMIN_CONFIG / name}")
    content = Path(source).read_text() if override is None else override
    for placeholder, value in (replacements or {}).items():
        content = content.replace(placeholder, value)
    write(EFFECTIVE / name, content, mode=0o644 if override is None else 0o600)
    return content
