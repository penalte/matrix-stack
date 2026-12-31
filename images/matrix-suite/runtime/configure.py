"""Generate Matrix Suite's runtime configuration from the environment and /data.

The entrypoint runs this as root before supervisord starts. It validates the
deployment settings, creates first-start secrets, merges the editable overrides
in /data/config and writes each service's configuration to /run/matrix-suite.
"""

import base64
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

import yaml

import database
from preflight import save_inventory
from registrations import configure_registrations
from maintenance import metrics_enabled
from environment import origin, proxy_trust, require_separate_hosts, server_name, turn_server, warn
from settings import (
    CONFIG, apply_config_owner, editable_directory, prepare_config, prepare_secrets,
    regular_file, remove_previews, render_native, require_persisted, resolve, secret, seed, write,
)


RUNTIME = Path("/run/matrix-suite")
IDENTITY = Path("/data/server-name")
# Files the operator adds for Element Web. nginx serves them at /branding/.
BRANDING = Path("/data/branding")
BRANDING_FILES = (
    (("branding", "auth_header_logo_url"), ("logo.svg", "logo.png", "logo.webp")),
    (("branding", "welcome_background_url"), ("background.jpg", "background.jpeg", "background.png", "background.webp")),
    (("embedded_pages", "welcome_url"), ("welcome.html",)),
    (("embedded_pages", "home_url"), ("home.html",)),
)
PROVIDER_ID = "01KF5QNHKZBS6DVJN4WQMX68AG"
RTC_PROXY_PREFIX = "rtc/livekit"
# Matrix Suite 0.1.0 also ran LiveKit and lk-jwt-service. Their settings now belong to matrix-rtc.
RETIRED_OVERRIDES = ("livekit.yaml", "rtc-auth.yaml")
RETIRED_VARIABLES = ("MATRIX_RTC_NODE_IP",)


def runtime_config(name, content, user="root", mode=0o600):
    write(RUNTIME / name, json.dumps(content, indent=2) + "\n", user, mode)


def listener(name, port, resources, prefix=None):
    value = {
        "name": name,
        "binds": [{"host": "127.0.0.1", "port": port}],
        "resources": [
            {"name": resource} if isinstance(resource, str) else resource
            for resource in resources
        ],
    }
    if prefix:
        value["prefix"] = prefix
    return value


def check_identity(name):
    if IDENTITY.exists() and IDENTITY.read_text().strip() != name:
        raise SystemExit("MATRIX_SERVER_NAME differs from the name initialized in /data")

    data = IDENTITY.parent
    postgres = data / "postgres"
    synapse = data / "synapse"
    keys = data / "secrets"
    marker = data / ".suite-initialized"
    # Also recognize releases predating the marker. Empty service directories
    # are created by the entrypoint even when configuration validation fails.
    pending = data / ".suite-bootstrap"
    if pending.exists() and not marker.exists():
        with regular_file(pending) as stream:
            if pending.stat().st_uid or stream.read() != name + "\n" + database.identity():
                raise SystemExit("Interrupted first start requires the original server and database")
        if postgres.exists() and any(postgres.iterdir()):
            require_persisted(postgres / "PG_VERSION", postgres / "global/pg_control")
        require_persisted(*(keys / key for key in (
            "mas-encryption", "mas-rsa.pem", "synapse-mas", "synapse-macaroon", "synapse-db", "mas-db")))
    elif marker.exists() or IDENTITY.exists() or any(
        path.exists() and any(path.iterdir()) for path in (postgres, synapse)
    ):
        require_persisted(IDENTITY, *(() if database.external() else
                          (postgres / "PG_VERSION", postgres / "global/pg_control")),
                          synapse / "signing.key", *(keys / key for key in (
                              "mas-encryption", "mas-rsa.pem", "synapse-mas", "synapse-macaroon",
                              "synapse-db", "mas-db")))
    tokens = [keys / "rtc-as", keys / "rtc-hs"]
    if (data / ".rtc-registered").exists() or any(path.exists() for path in tokens):
        require_persisted(*tokens)



def branding_defaults():
    """Point Element Web at the well-known files in /data/branding, such as logo.svg.

    element-web.yaml can still override each of these settings.
    """
    editable_directory(BRANDING)
    defaults = {}
    for (section, key), names in BRANDING_FILES:
        found = next((name for name in names
                      if (BRANDING / name).is_file() and not (BRANDING / name).is_symlink()), None)
        if found:
            defaults.setdefault(section, {})[key] = f"/branding/{found}"
    return defaults


def oidc_client_secret():
    """Return the OIDC client secret from MATRIX_OIDC_CLIENT_SECRET, or else /data/secrets/oidc.

    The entrypoint removes the variable before the services start, so only MAS
    receives the secret, through its configuration.
    """
    if value := os.getenv("MATRIX_OIDC_CLIENT_SECRET", "").strip():
        return value
    return secret("oidc", missing=(
        "Set MATRIX_OIDC_CLIENT_SECRET to the OIDC client secret, or put it in /data/secrets/oidc"
    ))


def report_retired_settings():
    for variable in RETIRED_VARIABLES:
        if os.getenv(variable):
            warn(f"{variable} is ignored. Set it on matrix-rtc, which now runs LiveKit.")
    for name in RETIRED_OVERRIDES:
        if (CONFIG / name).exists():
            warn(f"{CONFIG / name} is no longer used. Move its settings to /data/config/{name} on matrix-rtc.")
    remove_previews(*RETIRED_OVERRIDES)


def database_bootstrap(passwords):
    sql = []
    for role, password in passwords.items():
        if not re.fullmatch(r"[a-f0-9]{64}", password):
            raise SystemExit("Generated database credentials have an invalid format")
        sql.extend([
            f"SELECT 'CREATE ROLE {role} LOGIN' WHERE NOT EXISTS "
            f"(SELECT FROM pg_roles WHERE rolname = '{role}') \\gexec",
            f"ALTER ROLE {role} PASSWORD '{password}';",
            f"SELECT 'CREATE DATABASE {role} OWNER {role} TEMPLATE template0 "
            f"ENCODING ''UTF8'' LC_COLLATE ''C'' LC_CTYPE ''C''' WHERE NOT EXISTS "
            f"(SELECT FROM pg_database WHERE datname = '{role}') \\gexec",
        ])
    write(RUNTIME / "bootstrap.sql", "\n".join(sql) + "\n")


def register_rtc_authorizer(name, target):
    """Register matrix-rtc's lk-jwt-service as a Synapse application service.

    Synapse forwards clients' /rtc/livekit/ requests to the target with the
    hs_token (MSC4512). The service checks room membership with the as_token
    (MSC4502) and acts for local users when it schedules their call-leave
    events, so its user namespace covers this server's users only.
    """
    tokens = {
        "as_token": secret("rtc-as", secrets.token_hex),
        "hs_token": secret("rtc-hs", secrets.token_hex),
    }
    registration = resolve("rtc-registration.yaml", {
        "id": "lk-jwt-service",
        **tokens,
        "sender_localpart": "_lk_jwt_service",
        "namespaces": {"users": [{"exclusive": False, "regex": f"@.*:{re.escape(name)}"}]},
        "url": None,
        "io.element.msc4502.scopes": ["urn:matrix:client:io.element.msc4502:rooms:is_joined"],
        "io.element.msc4512.proxy_prefix": RTC_PROXY_PREFIX,
        "io.element.msc4512.proxy_url": target.url,
    })
    if any(registration.get(key) != value for key, value in tokens.items()):
        raise SystemExit(
            "Keep the RTC tokens in /data/secrets/rtc-as and /data/secrets/rtc-hs, which matrix-rtc "
            "also reads, instead of overriding them in rtc-registration.yaml"
        )
    runtime_config("rtc-registration.json", registration, "matrix-synapse")


def configure_ketesa(public, branding):
    instance = {"disabled": {"federation": False, "registration_tokens": False, "attributions": False}}
    for field, key in (("logo_url", "auth_header_logo_url"), ("background_url", "welcome_background_url")):
        if key in branding:
            instance[field] = public.url + branding[key]
    options = resolve("ketesa.yaml", {
        "restrictBaseUrl": public.url, "wellKnownDiscovery": False,
        "externalAuthProvider": True, "corsCredentials": "same-origin",
        "asManagedUsers": [], "menu": [], "instance": instance,
    }, locked=("restrictBaseUrl", "wellKnownDiscovery"))
    if "etkeccAdmin" in options:
        raise SystemExit("ketesa.yaml uses local instance settings, remove etkeccAdmin")
    if options.get("corsCredentials") not in ("same-origin", "omit"):
        raise SystemExit("ketesa.yaml corsCredentials must be same-origin or omit")
    instance = options.pop("instance")
    if not isinstance(instance, dict) or not isinstance(instance.get("disabled"), dict):
        raise SystemExit("ketesa.yaml instance and instance.disabled must be mappings")
    runtime_config("ketesa.json", options, mode=0o644)
    runtime_config("ketesa-instance.json", instance, mode=0o644)


def support():
    from urllib.parse import urlsplit
    path = RUNTIME / "well-known-support.json"
    data = resolve("support.yaml", {})
    if not data:
        path.unlink(missing_ok=True)
        return
    contacts = data.get("contacts", [])
    if set(data) - {"contacts", "support_page"} or not isinstance(contacts, list):
        raise SystemExit("Expected contacts or support_page in support.yaml")
    if "support_page" in data:
        value = data["support_page"]
        url = urlsplit(value) if isinstance(value, str) else None
        if not url or url.scheme != "https" or not url.hostname or url.username is not None:
            raise SystemExit("Use a public HTTPS support_page")
    elif not contacts:
        raise SystemExit("Expected at least one support contact")
    for item in contacts:
        if (not isinstance(item, dict) or set(item) - {"role", "matrix_id", "email_address"}
                or not all(isinstance(v, str) for v in item.values())
                or not re.fullmatch(r"[a-zA-Z0-9_-]+(?:[.][a-zA-Z0-9_-]+)+", item.get("role", ""))
                or not ("email_address" in item or "matrix_id" in item)
                or ("matrix_id" in item and not re.fullmatch(r"@[^:\s]+:\S+", item["matrix_id"]))
                or ("email_address" in item and not re.fullmatch(r"[^@\s]+@[^@\s]+", item["email_address"]))):
            raise SystemExit("Invalid public contact in support.yaml")
    runtime_config(path.name, data, mode=0o644)


def configure_element_admin(name, public):
    admin = Path("/srv/element-admin/index.html").read_text()
    if admin.count("APP_CONFIG_PLACEHOLDER") != 1:
        raise SystemExit("Element Admin HTML does not have exactly one runtime configuration placeholder")
    profile = os.getenv("MATRIX_ELEMENT_ADMIN_PROFILE") or "discover"
    if profile not in ("discover", "local", "locked"):
        raise SystemExit("MATRIX_ELEMENT_ADMIN_PROFILE must be discover, local or locked")
    options = {"serverName": name}
    roots = {"synapseApiRoot": public.url + "/", "masApiRoot": public.url + "/auth/"}
    if profile != "discover":
        options.update(roots, lockedDown=profile == "locked")
    admin_options = resolve("element-admin.yaml", options, locked=("serverName",))
    headers = Path("/opt/matrix-suite/browser-headers.conf").read_text()
    if profile == "locked":
        if any(admin_options.get(k) != v for k, v in options.items()):
            raise SystemExit("Locked Element Admin requires the generated local API roots and lockedDown")
        headers += ('add_header Content-Security-Policy "default-src \'self\'; base-uri \'none\'; '
                    'object-src \'none\'; frame-ancestors \'self\'; img-src \'self\' data: blob:; '
                    'style-src \'self\' \'unsafe-inline\'; worker-src \'self\' blob:" always;\n')
    write(RUNTIME / "admin-headers.conf", headers)
    injected = base64.b64encode(json.dumps(admin_options).encode()).decode()
    write(RUNTIME / "admin.html", admin.replace("APP_CONFIG_PLACEHOLDER", injected), mode=0o644)


def main():
    web_client = os.getenv("MATRIX_WEB_CLIENT", "element")
    if web_client not in ("element", "sable"):
        raise SystemExit("MATRIX_WEB_CLIENT must be element or sable")
    admin_ui = os.getenv("MATRIX_ADMIN_UI", "ketesa")
    if admin_ui not in ("ketesa", "element", "none"):
        raise SystemExit("MATRIX_ADMIN_UI must be ketesa, element or none")
    name = server_name()
    public = origin("MATRIX_PUBLIC_URL")
    rtc = origin("MATRIX_RTC_URL", required=False)
    rtc_internal = origin("MATRIX_RTC_INTERNAL_URL", required=False, internal=True)
    if rtc:
        require_separate_hosts(public, rtc)
    elif rtc_internal:
        raise SystemExit("Set MATRIX_RTC_URL together with MATRIX_RTC_INTERNAL_URL")
    trust = proxy_trust()
    turn = turn_server()
    if name != public.hostname:
        print(f"Publish Matrix discovery on the server-name host {name}. See the reverse proxy guide.",
              file=sys.stderr)

    database.guard()
    check_identity(name)
    prepare_secrets()
    config_owner = prepare_config()
    report_retired_settings()
    seed("postgresql.conf")

    synapse_password = secret("synapse-db", None if database.external() else secrets.token_hex)
    mas_password = secret("mas-db", None if database.external() else secrets.token_hex)
    shared = secret("synapse-mas", secrets.token_hex)
    if not database.external():
        database_bootstrap({"synapse": synapse_password, "mas": mas_password})

    synapse = {
        "server_name": name,
        "public_baseurl": public.url + "/",
        "report_stats": False,
        "signing_key_path": "/data/synapse/signing.key",
        "macaroon_secret_key": secret("synapse-macaroon", secrets.token_hex),
        # Synapse's own default, set explicitly so it does not warn on every start.
        "trusted_key_servers": [{"server_name": "matrix.org"}],
        "suppress_key_server_warning": True,
        "media_store_path": "/data/synapse/media",
        "listeners": [{"port": 8008, "bind_addresses": ["127.0.0.1"], "type": "http",
                       "tls": False, "x_forwarded": True,
                       "resources": [{"names": ["client", "openid", "federation"]}]}],
        "database": {"name": "psycopg2", "args": {"host": "127.0.0.1", "database": "synapse",
                                                 "user": "synapse", "password": synapse_password}},
        "matrix_authentication_service": {
            "enabled": True, "endpoint": "http://127.0.0.1:8091/auth/", "secret": shared,
        },
        "experimental_features": {"msc3266_enabled": True, "msc4222_enabled": True},
        "max_event_delay_duration": "24h",
        "rc_delayed_event_mgmt": {"per_second": 1, "burst_count": 20},
        "rc_message": {"per_second": 0.5, "burst_count": 30},
    }
    runtime_config("logging.json", {
        "version": 1, "disable_existing_loggers": False,
        "formatters": {"standard": {"format": "%(asctime)s %(name)s %(levelname)s %(message)s"}},
        "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "standard"}},
        "root": {"level": "INFO", "handlers": ["console"]},
        "loggers": {name: {"level": "WARNING"} for name in
                    ("synapse.access.http", "synapse.util.httpresourcetree")},
    }, "matrix-synapse")
    synapse["log_config"] = str(RUNTIME / "logging.json")
    well_known_client = {"m.homeserver": {"base_url": public.url}}

    if rtc:
        transport = {"url": f"{rtc.websocket}/livekit/sfu", "livekit_service_url": f"{rtc.url}/livekit/jwt"}
        register_rtc_authorizer(name, rtc_internal or rtc)
        synapse["app_service_config_files"] = [str(RUNTIME / "rtc-registration.json")]
        synapse["experimental_features"].update(
            {"msc4143_enabled": True, "msc4502_enabled": True, "msc4512_enabled": True}
        )
        synapse["matrix_rtc"] = {"advertise_msc4195_stable": True, "transports": [
            {"type": "m.livekit", **transport}, {"type": "livekit", **transport},
        ]}
        well_known_client["org.matrix.msc4143.rtc_foci"] = [
            {"type": "livekit", "livekit_service_url": transport["livekit_service_url"]},
        ]
    else:
        print("Calls are off. Set MATRIX_RTC_URL to your matrix-rtc address to turn them on.", file=sys.stderr)
        remove_previews("rtc-registration.yaml")

    if turn:
        synapse["turn_shared_secret"] = secret("turn")
        synapse["turn_uris"] = turn.uris()

    assets = "/usr/local/share/mas-cli"
    mas = {
        "http": {"public_base": public.url + "/auth/", "listeners": [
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
            "id": PROVIDER_ID, "issuer": issuer,
            "human_name": os.getenv("MATRIX_OIDC_NAME", "").strip() or "Single sign-on",
            "client_id": client_id, "client_secret": oidc_client_secret(),
            "scope": "openid profile email", "token_endpoint_auth_method": "client_secret_basic",
            # Create the account from the provider's details without a confirmation screen.
            "claims_imports": {
                "skip_confirmation": True,
                "localpart": {"action": "require", "template": "{{ user.preferred_username | lower }}"},
                "displayname": {"action": "force", "template": "{{ user.name }}"},
                "email": {"action": "force", "template": "{{ user.email }}"},
            },
        }]}

    force_reauth = os.getenv("MATRIX_OIDC_FORCE_REAUTH", "false").strip().lower()
    if force_reauth not in ("true", "false"):
        raise SystemExit("MATRIX_OIDC_FORCE_REAUTH must be true or false")
    logout = os.getenv("MATRIX_OIDC_BACKCHANNEL_LOGOUT", "do_nothing").strip()
    if logout not in ("do_nothing", "logout_browser_only", "logout_all"):
        raise SystemExit("Invalid MATRIX_OIDC_BACKCHANNEL_LOGOUT policy")
    if force_reauth == "true" or logout != "do_nothing":
        if not issuer:
            raise SystemExit("OIDC session policies require MATRIX_OIDC_ISSUER")
        if force_reauth == "true":
            mas["account"] = {"reauthentication_provider": PROVIDER_ID}
        if logout != "do_nothing":
            mas["upstream_oauth2"]["providers"][0]["on_backchannel_logout"] = logout

    if database.external():
        db_args, db_uri = database.settings()
        synapse["database"]["args"] = db_args
        mas["database"]["uri"] = db_uri
    from storage import media_defaults
    media_defaults(synapse)
    if metrics_enabled():
        synapse["enable_metrics"] = True
        synapse["listeners"].append({"type": "metrics", "port": 9090, "bind_addresses": ["0.0.0.0"]})
        metrics = listener("metrics", 9091, ["prometheus"])
        metrics["binds"][0]["host"] = "0.0.0.0"
        mas["http"]["listeners"].append(metrics)
        mas["telemetry"] = {"metrics": {"exporter": "prometheus"}}

    for key in ("MATRIX_QR_LOGIN", "MATRIX_FEDERATION"):
        choice = os.environ.get(key) or "inherit"
        if choice not in ("inherit", "true", "false"):
            raise SystemExit(f"{key} must be inherit, true or false")
        if key == "MATRIX_QR_LOGIN" and choice != "inherit":
            synapse["experimental_features"]["msc4108_enabled"] = choice == "true"
        if key == "MATRIX_FEDERATION" and choice == "false":
            synapse["federation_domain_whitelist"] = []
    synapse = resolve("synapse.yaml", synapse,
                      finalize=lambda config: configure_registrations(config, RUNTIME, bool(rtc)))
    features = synapse.get("experimental_features", {})
    if features.get("msc4108_enabled") and features.get("msc4108_delegation_endpoint") is not None:
        raise SystemExit("Set MATRIX_QR_LOGIN=inherit when delegating MSC4108 in synapse.yaml")
    mas = resolve("mas.yaml", mas)
    if database.external() and (synapse["database"]["args"] != db_args or mas["database"]["uri"] != db_uri):
        raise SystemExit("External database conflicts with Synapse or MAS overrides")
    providers = (mas.get("upstream_oauth2") or {}).get("providers") or []
    enabled = [p for p in providers if isinstance(p, dict) and p.get("enabled", True) is True]
    if force_reauth == "true" or logout != "do_nothing":
        provider = next((p for p in enabled if p.get("id") == PROVIDER_ID), None)
        if not provider:
            raise SystemExit("OIDC session policies require the generated provider to be enabled")
        if force_reauth == "true" and mas.get("account", {}).get("reauthentication_provider") != PROVIDER_ID:
            raise SystemExit("mas.yaml conflicts with MATRIX_OIDC_FORCE_REAUTH")
        if logout != "do_nothing" and provider.get("on_backchannel_logout") != logout:
            raise SystemExit("mas.yaml conflicts with MATRIX_OIDC_BACKCHANNEL_LOGOUT")
    if not mas.get("passwords", {}).get("enabled", True) and not enabled:
        raise SystemExit("mas.yaml turns off password sign-in and no OIDC provider is enabled, so nobody could sign in")
    if synapse.get("server_name") != name or mas.get("matrix", {}).get("homeserver") != name:
        raise SystemExit("Synapse and MAS must use the initialized MATRIX_SERVER_NAME")
    runtime_config("synapse.json", synapse, "matrix-synapse")
    runtime_config("mas.json", mas, "matrix-mas")
    if expected := mas.get("account", {}).get("reauthentication_provider"):
        # Older binaries may silently discard unknown settings. Never log the
        # configuration dump, which includes the provider's client secret.
        result = subprocess.run(
            ["mas-cli", "config", "dump", "--config", str(RUNTIME / "mas.json")],
            capture_output=True, check=False,
        )
        try:
            effective = yaml.safe_load(result.stdout) if result.returncode == 0 else {}
        except yaml.YAMLError:
            raise SystemExit("Unable to read the effective MAS configuration") from None
        if effective.get("account", {}).get("reauthentication_provider") != expected:
            raise SystemExit("MAS did not accept account.reauthentication_provider. Check the image and configuration.")
    branding = branding_defaults()
    if web_client == "sable":
        remove_previews("element-web.yaml")
        web = resolve("sable.yaml", {
            "homeserverList": [name], "defaultHomeserver": 0,
            "allowCustomHomeservers": False,
        }, locked=("homeserverList", "defaultHomeserver"))
    else:
        remove_previews("sable.yaml")
        call = os.getenv("MATRIX_ELEMENT_CALL") or "inherit"
        if call not in ("inherit", "exclusive"):
            raise SystemExit("MATRIX_ELEMENT_CALL must be inherit or exclusive")
        preset = {"element_call": {"use_exclusively": True}} if call == "exclusive" else {}
        web = resolve("element-web.yaml", {**preset, "default_server_config": {"m.homeserver": {
            "base_url": public.url, "server_name": name,
        }}, "disable_custom_urls": True, "disable_guests": True, **branding},
            locked=(("default_server_config", "m.homeserver"),),
            forbidden=("defaultServerConfig", "default_server_name", "defaultServerName",
                       "default_hs_url", "defaultHsUrl", "fallback_hs_url", "fallbackHsUrl"))
    runtime_config(f"{web_client}.json", web, mode=0o644)
    support()
    runtime_config("well-known-client.json", well_known_client, mode=0o644)
    runtime_config("well-known-server.json", {"m.server": f"{public.hostname}:{public.port}"}, mode=0o644)

    if admin_ui == "ketesa":
        configure_ketesa(public, branding.get("branding", {}))
    else:
        remove_previews("ketesa.yaml")
    if admin_ui == "element":
        configure_element_admin(name, public)
    else:
        remove_previews("element-admin.yaml")

    nginx = render_native("nginx.conf", "/opt/matrix-suite/nginx.conf", {
        "@WEB_CLIENT@": web_client, "@ADMIN_UI@": admin_ui, "@SCHEME@": public.scheme, "@TRUST@": trust,
        "/data/config/nginx-extra.conf": str(RUNTIME / "nginx-extra.conf"),
    })
    write(RUNTIME / "nginx.conf", nginx)
    write(RUNTIME / "nginx-extra.conf", render_native("nginx-extra.conf", "/opt/matrix-suite/nginx-extra.conf"))
    write(RUNTIME / "supervisord.conf", render_native("supervisord.conf", "/opt/matrix-suite/supervisord.conf"))
    save_inventory()
    from effective import record
    record(RUNTIME, nginx)
    apply_config_owner(config_owner)
    if rtc:
        write(IDENTITY.parent / ".rtc-registered", "1\n", durable=True)
    if not IDENTITY.exists() and not (IDENTITY.parent / ".suite-initialized").exists():
        write(IDENTITY.parent / ".suite-bootstrap", name + "\n" + database.identity(), durable=True)
    if database.external() and not database.MARKER.exists():
        write(database.MARKER, database.identity() + "\n", durable=True)
    if not IDENTITY.exists():
        write(IDENTITY, name + "\n", durable=True)


if __name__ == "__main__":
    main()
