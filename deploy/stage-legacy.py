"""Run with the role image as a one-off Python entrypoint. Trusted cold archives only."""
import hashlib
import os
from pathlib import Path
import re
import sys
import tarfile


def main(role):
    required = {
        "matrix-suite": {"server-name", "postgres/PG_VERSION", "postgres/global/pg_control",
                         "synapse/signing.key", "secrets/mas-rsa.pem", "secrets/mas-encryption"},
        "matrix-rtc": {"secrets/livekit-api", "secrets/rtc-as", "secrets/rtc-hs"},
    }[role]
    data, source = Path("/data"), Path("/legacy")
    if (os.getpid() != 1 or not data.is_mount() or any(data.iterdir()) or not source.is_mount()
            or not os.statvfs(source).f_flag & os.ST_RDONLY):
        raise SystemExit("Require a one-off container, empty /data and read-only /legacy")
    sums = (source / "SHA256SUMS").read_text()
    expected = re.findall(r"^([a-f0-9]{64}) [ *](?:\./)?data\.tar$", sums, re.M)
    with (source / "data.tar").open("rb") as stream:
        if expected != [hashlib.file_digest(stream, "sha256").hexdigest()]:
            raise SystemExit("Legacy checksum mismatch")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:") as archive:
            names = set()
            for item in archive:
                path = Path(item.name)
                if (path.is_absolute() or ".." in path.parts or path in names
                        or not (item.isfile() or item.isdir()) or item.mode & 0o4000
                        or (item.isfile() and item.mode & 0o2000)):
                    raise SystemExit("Require a plain cold archive of regular files and directories")
                names.add(path)
            if not required.issubset(map(str, names)):
                raise SystemExit("Wrong role or incomplete legacy backup")
            if role == "matrix-suite" and ("postgres/postmaster.pid" in map(str, names)
                    or archive.extractfile(next(i for i in archive if Path(i.name) == Path("postgres/PG_VERSION"))).read(32).strip() != b"17"):
                raise SystemExit("Require a stopped PostgreSQL 17 cluster")
            archive.extractall(data, numeric_owner=True, filter="fully_trusted")
    print("Staged verified cold archive for", role)


if __name__ == "__main__":
    main(sys.argv[1])
