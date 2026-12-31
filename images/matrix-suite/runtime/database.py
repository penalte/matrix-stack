"""PostgreSQL connections and portable dumps. No provider credentials in argv."""
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, urlencode

from settings import secret, write

DATA = Path("/data")
RUN = Path("/run/matrix-suite")
OIDS = DATA / ".database-oids"
MARKER = DATA / ".external-postgres"
DATABASES = ("synapse", "mas")
PG = Path("/usr/lib/postgresql/17/bin")


def external():
    return bool(os.getenv("MATRIX_DB_HOST"))


def connection(db):
    host = os.getenv("MATRIX_DB_HOST") or "127.0.0.1"
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", host):
        raise SystemExit("MATRIX_DB_HOST requires a DNS name or IPv4 address")
    port = (os.getenv("MATRIX_DB_PORT") or "5432") if external() else "5432"
    mode = (os.getenv("MATRIX_DB_SSLMODE") or "verify-full") if external() else "disable"
    if not port.isdecimal() or not 1 <= int(port) <= 65535 or mode not in ("verify-full", "disable"):
        raise SystemExit("Invalid MATRIX_DB_PORT or MATRIX_DB_SSLMODE (verify-full or disable)")
    args = {"host": host, "port": int(port),
            "user": db, "database": db, "password": secret(db + "-db"),
            "sslmode": mode}
    if args["sslmode"] == "verify-full":
        args["sslrootcert"] = str(RUN / "db-ca.crt")
        if db == "synapse":
            # Use server-authenticated TLS. libpq must not probe root's client keys.
            args["sslcertmode"] = "disable"
    return args


def identity():
    if not external():
        return "local"
    args = connection("mas")
    return f"{args['host']}:{args['port']}"


def guard():
    if (DATA / ".import-pending").exists():
        raise SystemExit("Incomplete database import. Recover into new empty destinations.")
    if MARKER.exists():
        if not external() or MARKER.read_text().strip() != identity():
            raise SystemExit("External database changed. Use a portable migration to switch databases.")
    elif external() and ((DATA / "server-name").exists() or (DATA / "postgres/PG_VERSION").exists()):
        raise SystemExit("Use matrixctl migrate export and import to switch an existing database")


def prepare_ca():
    if external() and connection("mas")["sslmode"] == "verify-full":
        write(RUN / "db-ca.crt", secret("db-ca.crt") + "\n", mode=0o644)


def settings():
    prepare_ca()
    args = connection("mas")
    query = urlencode({k: v for k, v in args.items() if k.startswith("ssl")})
    uri = f"postgresql://mas:{quote(args['password'], safe='')}@{identity()}/mas?{query}"
    return connection("synapse"), uri


def environment(db):
    args = connection(db)
    return {"PATH": os.environ["PATH"], "PGCONNECT_TIMEOUT": "8",
            **{"PG" + key.upper(): str(value) for key, value in args.items()}}


def sql(db, statement):
    return subprocess.check_output([PG / "psql", "-XAt", "-v", "ON_ERROR_STOP=1", "-c", statement],
                                   env=environment(db), text=True).strip()


def validate(empty=False):
    for db in DATABASES:
        if sql(db, "SELECT current_setting('server_version_num')::int / 10000, "
                   "current_setting('server_encoding'), datcollate, datctype FROM pg_database "
                   "WHERE datname=current_database()") != "17|UTF8|C|C":
            raise SystemExit(f"{db} needs PostgreSQL 17 with UTF8 and C locale")
        if empty and sql(db, "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                             "WHERE n.nspname='public'") != "0":
            raise SystemExit(f"Refusing nonempty destination database {db}")


def check_oids(record=False):
    """Catch replaced databases at an unchanged endpoint without extra privileges."""
    expected = os.getenv("MATRIX_DB_SYSTEM_ID")
    if external() and expected:
        if not re.fullmatch(r"[0-9]{1,20}", expected) or any(
                sql(db, "SELECT system_identifier FROM pg_control_system()") != expected for db in DATABASES):
            raise SystemExit("External PostgreSQL system identifier changed. Verify the destination.")
    observed = "\n".join(sql(db, "SELECT oid FROM pg_database WHERE datname=current_database()")
                         for db in DATABASES) + "\n"
    if OIDS.exists():
        if OIDS.read_text() != observed:
            raise SystemExit("External database OID changed. Verify the destination before recovery.")
    elif record:
        write(OIDS, observed, durable=True)


def idle_state():
    state = []
    for db in DATABASES:
        row = sql(db, "SELECT numbackends, tup_inserted, tup_updated, tup_deleted, stats_reset "
                  "FROM pg_stat_database WHERE datname=current_database()")
        if not row.startswith("1|"):
            raise SystemExit("Stop all other database clients before offline export")
        state.append(row)
    return state


def dump(folder):
    for db in DATABASES:
        path = folder / (db + ".dump")
        with path.open("xb") as stream:
            subprocess.run([PG / "pg_dump", "--format=custom", "--no-owner", "--no-privileges"],
                           env=environment(db), stdout=stream, check=True)
        subprocess.run([PG / "pg_restore", "--list", path], stdout=subprocess.DEVNULL, check=True)


def load(folder, names=DATABASES):
    validate(empty=True)
    for db in names:
        subprocess.run([PG / "pg_restore", "--single-transaction", "--no-owner", "--no-privileges",
                        "--exit-on-error", "--dbname", db, folder / (db + ".dump")],
                       env=environment(db), check=True)


if __name__ == "__main__":
    initialized = (DATA / ".suite-initialized").exists()
    validate(empty=not initialized)
    if initialized:
        for db in DATABASES:
            if sql(db, "SELECT to_regclass('public.users') IS NOT NULL") != "t":
                raise SystemExit(f"Missing existing {db} schema. Check the external database.")
    check_oids(record=True)
    write(MARKER, identity() + "\n", durable=True)
