import base64
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import sys
from urllib.parse import urlsplit

from settings import apply_config_owner, directory, prepare_config, regular_file, render_native, resolve, seed, write


RUNTIME = Path("/run/matrix-suite")
SECRETS = Path("/data/secrets")
PROVIDER_ID = "01KF5QNHKZBS6DVJN4WQMX68AG"


def config(name, content, user="root", mode=0o600):
    write(RUNTIME / name, json.dumps(content, indent=2) + "\n", user, mode)


def secret(name, generate=None):
    path = SECRETS / name
    if not path.exists() and generate:
        write(path, generate(), durable=True)
    try:
        with regular_file(path) as file:
            if value := file.read().strip():
                return value
    except FileNotFoundError:
        pass
    raise SystemExit(f"Provide or restore the nonempty secret in {path}")


def port(name):
    raw = os.getenv(name)
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        raise SystemExit(f"{name} must be a port number") from None
    if not 1 <= value <= 65535:
        raise SystemExit(f"{name} must be between 1 and 65535")
    return value


def listener(name, port_number, resources, prefix=None):
    value = {
        "name": name,
        "binds": [{"host": "127.0.0.1", "port": port_number}],
        "resources": [
            {"name": resource} if isinstance(resource, str) else resource
            for resource in resources
        ],
    }
    if prefix:
        value["prefix"] = prefix
    return value


def main():
    name = os.environ.get("MATRIX_SERVER_NAME", "")
    public = os.environ.get("MATRIX_PUBLIC_URL", "").rstrip("/")
    origin = urlsplit(public)
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", name):
        raise SystemExit("Set MATRIX_SERVER_NAME to a DNS name in lowercase")
    if (origin.scheme not in ("https", "http") or not origin.hostname
        or origin.path or origin.query or origin.fragment or origin.username
        or origin.password or (origin.scheme == "http" and origin.hostname != "localhost")):
        raise SystemExit("MATRIX_PUBLIC_URL must be an HTTPS origin or http://localhost for tests")
    if not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]+)?", origin.netloc):
        raise SystemExit("MATRIX_PUBLIC_URL must use a lowercase DNS hostname and optional port")
    try:
        public_port = origin.port or (443 if origin.scheme == "https" else 80)
    except ValueError:
        raise SystemExit("MATRIX_PUBLIC_URL must use a valid TCP port") from None
    node_ip = os.getenv("MATRIX_RTC_NODE_IP")
    if node_ip:
        try:
            node_ip = str(ipaddress.ip_address(node_ip))
        except ValueError:
            raise SystemExit("MATRIX_RTC_NODE_IP must be a single IPv4 or IPv6 address") from None
    proxy = os.getenv("MATRIX_PROXY_CIDR", "")
    proxy_config = ""
    if proxy:
        try:
            subnet = ipaddress.ip_network(proxy)
        except ValueError:
            try:
                network = ipaddress.ip_network(proxy, strict=False)
            except ValueError:
                raise SystemExit("MATRIX_PROXY_CIDR must be an IPv4 or IPv6 address or CIDR") from None
            raise SystemExit(
                f"MATRIX_PROXY_CIDR {proxy} has host bits set. Use {proxy.split('/')[0]} for one proxy, "
                f"or {network} only if every address in that network is a trusted proxy"
            ) from None
        proxy_config = f"set_real_ip_from {subnet};\nreal_ip_header X-Forwarded-For;"
    else:
        print("Warning: MATRIX_PROXY_CIDR is unset. Behind a reverse proxy, per-IP limits see the proxy address.", file=sys.stderr)
    if name != origin.hostname:
        print(f"Publish Matrix discovery on the server-name host {name}. See the reverse proxy guide.", file=sys.stderr)

    identity = Path("/data/server-name")
    if identity.exists() and identity.read_text().strip() != name:
        raise SystemExit("MATRIX_SERVER_NAME differs from the name initialized in /data")
    if not identity.exists():
        write(identity, name + "\n", durable=True)
    directory(SECRETS, 0o700)
    os.chown(SECRETS, 0, 0, follow_symlinks=False)
    SECRETS.chmod(0o700)
    config_owner = prepare_config()
    seed("postgresql.conf", "# PostgreSQL overrides. Database access is local to the container.\n")

    synapse_password = secret("synapse-db", secrets.token_hex)
    mas_password = secret("mas-db", secrets.token_hex)
    shared = secret("synapse-mas", secrets.token_hex)
    rtc_key = secret("livekit-api", secrets.token_hex)
    for password in (synapse_password, mas_password):
        if not re.fullmatch(r"[a-f0-9]{64}", password):
            raise SystemExit("Generated database credentials have an invalid format")

    sql = []
    for role, password in (("synapse", synapse_password), ("mas", mas_password)):
        sql.extend([
            f"SELECT 'CREATE ROLE {role} LOGIN' WHERE NOT EXISTS "
            f"(SELECT FROM pg_roles WHERE rolname = '{role}') \\gexec",
            f"ALTER ROLE {role} PASSWORD '{password}';",
            f"SELECT 'CREATE DATABASE {role} OWNER {role} TEMPLATE template0 "
            f"ENCODING ''UTF8'' LC_COLLATE ''C'' LC_CTYPE ''C''' WHERE NOT EXISTS "
            f"(SELECT FROM pg_database WHERE datname = '{role}') \\gexec",
        ])
    write(RUNTIME / "bootstrap.sql", "\n".join(sql) + "\n")

    auth = public + "/auth/"
    rtc = ("wss" if origin.scheme == "https" else "ws") + "://" + origin.netloc + "/livekit/sfu"
    jwt = public + "/livekit/jwt"
    transport = {"url": rtc, "livekit_service_url": jwt}
    registration = {
        "id": "lk-jwt-service",
        "as_token": secret("rtc-as", secrets.token_hex),
        "hs_token": secret("rtc-hs", secrets.token_hex),
        "sender_localpart": "_lk_jwt_service",
        "namespaces": {"users": [{"exclusive": False, "regex": ".*"}]},
        "url": None,
        "io.element.msc4502.scopes": ["urn:matrix:client:io.element.msc4502:rooms:is_joined"],
        "io.element.msc4512.proxy_prefix": "rtc/livekit",
        "io.element.msc4512.proxy_url": "http://127.0.0.1:8090",
    }
    registration = resolve("rtc-registration.yaml", registration)
    config("rtc-synapse.json", registration, "matrix-synapse")
    config("rtc-auth.json", registration, "matrix-rtc-auth")
    write(RUNTIME / "livekit-key", rtc_key, "matrix-rtc-auth")

    synapse = {
        "server_name": name,
        "public_baseurl": public + "/",
        "report_stats": False,
        "signing_key_path": "/data/synapse/signing.key",
        "media_store_path": "/data/synapse/media",
        "listeners": [{"port": 8008, "bind_addresses": ["127.0.0.1"], "type": "http",
                       "tls": False, "x_forwarded": True,
                       "resources": [{"names": ["client", "openid", "federation"]}]}],
        "database": {"name": "psycopg2", "args": {"host": "127.0.0.1", "database": "synapse",
                                                 "user": "synapse", "password": synapse_password}},
        "matrix_authentication_service": {
            "enabled": True, "endpoint": "http://127.0.0.1:8091/auth/", "secret": shared,
        },
        "app_service_config_files": [str(RUNTIME / "rtc-synapse.json")],
        "experimental_features": {
            "msc4502_enabled": True, "msc4512_enabled": True, "msc4143_enabled": True,
            "msc3266_enabled": True, "msc4222_enabled": True,
        },
        "max_event_delay_duration": "24h",
        "matrix_rtc": {"advertise_msc4195_stable": True, "transports": [
            {"type": "m.livekit", **transport}, {"type": "livekit", **transport},
        ]},
        "rc_delayed_event_mgmt": {"per_second": 1, "burst_count": 20},
        "rc_message": {"per_second": 0.5, "burst_count": 30},
    }

    assets = "/usr/local/share/mas-cli"
    mas = {
        "http": {"public_base": auth, "listeners": [
            listener("web", 8091, ["discovery", "human", "oauth", "graphql", "adminapi",
                                     {"name": "assets", "path": f"{assets}/assets/"}], "/auth"),
            listener("compatibility", 8092, ["compat"]),
        ]},
        "database": {"uri": f"postgresql://mas:{mas_password}@127.0.0.1/mas?sslmode=disable"},
        "matrix": {"kind": "synapse", "homeserver": name,
                   "endpoint": "http://127.0.0.1:8008", "secret": shared},
        "templates": {"path": f"{assets}/templates/", "assets_manifest": f"{assets}/manifest.json",
                      "translations_path": f"{assets}/translations/"},
        "policy": {"wasm_module": f"{assets}/policy.wasm"},
        "secrets": {
            "encryption": secret("mas-encryption", secrets.token_hex),
            "keys": [{"key": secret("mas-rsa.pem", lambda: subprocess.check_output(
                ["openssl", "genpkey", "-quiet", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"]
            ))}],
        },
        "passwords": {"enabled": True, "schemes": [{"version": 1, "algorithm": "argon2id"}]},
    }
    if issuer := os.getenv("MATRIX_OIDC_ISSUER"):
        if not (client_id := os.getenv("MATRIX_OIDC_CLIENT_ID")):
            raise SystemExit("MATRIX_OIDC_CLIENT_ID is required when using an OIDC issuer")
        mas["upstream_oauth2"] = {"providers": [{
            "id": PROVIDER_ID, "issuer": issuer, "human_name": os.getenv("MATRIX_OIDC_NAME", "Pocket ID"),
            "client_id": client_id, "client_secret": secret("oidc"),
            "scope": "openid profile email", "token_endpoint_auth_method": "client_secret_basic",
            "claims_imports": {"localpart": {"action": "require", "template": "{{ user.preferred_username }}"}},
        }]}

    livekit = {
        "bind_addresses": ["127.0.0.1"], "port": 7880,
        "rtc": {"tcp_port": 30001, "udp_port": 30002, "use_external_ip": True},
        "keys": {"matrix-suite": rtc_key}, "room": {"auto_create": False},
        "webhook": {"api_key": "matrix-suite", "urls": ["http://127.0.0.1:8090/sfu_webhook"]},
    }
    if node_ip:
        livekit["rtc"].update({"node_ip": node_ip, "use_external_ip": False})

    if host := os.getenv("MATRIX_TURN_HOST"):
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", host):
            raise SystemExit("MATRIX_TURN_HOST must be a lowercase DNS hostname")
        relays = [("udp", port("MATRIX_TURN_UDP_PORT")), ("tls", port("MATRIX_TURN_TLS_PORT"))]
        relays = [(protocol, number) for protocol, number in relays if number]
        if not relays:
            raise SystemExit("Set at least one TURN port with MATRIX_TURN_HOST")
        turn = secret("turn")
        write(RUNTIME / "turn", turn, "matrix-rtc")
        livekit["rtc"]["turn_servers"] = [
            {"host": host, "port": number, "protocol": protocol, "secret_file": str(RUNTIME / "turn")}
            for protocol, number in relays
        ]
        synapse["turn_shared_secret"] = turn
        synapse["turn_uris"] = [
            f"turns:{host}:{number}?transport=tcp" if protocol == "tls"
            else f"turn:{host}:{number}?transport=udp"
            for protocol, number in relays
        ]

    synapse = resolve("synapse.yaml", synapse)
    mas = resolve("mas.yaml", mas)
    if synapse.get("server_name") != name or mas.get("matrix", {}).get("homeserver") != name:
        raise SystemExit("Synapse and MAS must use the initialized MATRIX_SERVER_NAME")
    config("synapse.json", synapse, "matrix-synapse")
    config("mas.json", mas, "matrix-mas")
    config("livekit.json", resolve("livekit.yaml", livekit), "matrix-rtc")
    element = resolve("element-web.yaml", {"default_server_config": {"m.homeserver": {
        "base_url": public, "server_name": name,
    }}, "disable_custom_urls": True, "disable_guests": True})
    config("element.json", element, mode=0o644)
    config("well-known-client.json", {"m.homeserver": {"base_url": public},
        "org.matrix.msc4143.rtc_foci": [{"type": "livekit", "livekit_service_url": jwt}]}, mode=0o644)
    config("well-known-server.json", {"m.server": f"{origin.hostname}:{public_port}"}, mode=0o644)

    admin = Path("/srv/element-admin/index.html").read_text()
    if admin.count("APP_CONFIG_PLACEHOLDER") != 1:
        raise SystemExit("Element Admin HTML does not have exactly one runtime configuration placeholder")
    admin_options = resolve("element-admin.yaml", {"serverName": name})
    injected = base64.b64encode(json.dumps(admin_options).encode()).decode()
    write(RUNTIME / "admin.html", admin.replace("APP_CONFIG_PLACEHOLDER", injected), mode=0o644)
    nginx = render_native("nginx.conf", "/opt/matrix-suite/nginx.conf", {
        "@SCHEME@": origin.scheme, "@TRUST@": proxy_config,
        "/data/config/nginx-extra.conf": str(RUNTIME / "nginx-extra.conf"),
    })
    write(RUNTIME / "nginx.conf", nginx)
    nginx_extra = render_native("nginx-extra.conf", "/opt/matrix-suite/nginx-extra.conf")
    write(RUNTIME / "nginx-extra.conf", nginx_extra)
    supervisor = render_native("supervisord.conf", "/opt/matrix-suite/supervisord.conf")
    write(RUNTIME / "supervisord.conf", supervisor)
    rtc_environment = resolve("rtc-auth.yaml", {
        "LIVEKIT_JWT_BIND": "127.0.0.1:8090",
        "LIVEKIT_KEY": "matrix-suite",
        "LIVEKIT_SECRET_FROM_FILE": str(RUNTIME / "livekit-key"),
        "LIVEKIT_AS_REGISTRATION_FILE": str(RUNTIME / "rtc-auth.json"),
        "LIVEKIT_HS_SERVER_NAME": name, "LIVEKIT_URL": rtc,
        "LIVEKIT_ROOM_SERVICE_URL": "http://127.0.0.1:7880",
        "LIVEKIT_LOCAL_FEDERATION_URL": "http://127.0.0.1:8008",
        "LIVEKIT_CS_API_URL_OVERRIDES": f"{name}=http://127.0.0.1:8008",
    })
    if any(not re.fullmatch(r"[A-Z_][A-Z0-9_]*", key) or not isinstance(value, str)
           for key, value in rtc_environment.items()):
        raise SystemExit("rtc-auth.yaml must contain environment variable names and string values")
    write(RUNTIME / "rtc-env", "".join(
        f"export {key}={shlex.quote(value)}\n" for key, value in rtc_environment.items()
    ), "matrix-rtc-auth")
    apply_config_owner(config_owner)


if __name__ == "__main__":
    main()
