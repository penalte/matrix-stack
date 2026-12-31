"""Configuration regression tests, run only in fresh disposable containers."""

import json
import os
from pathlib import Path
import subprocess
import sys

data = Path("/data")
suite = Path("/opt/matrix-suite").exists()
image = "matrix-suite" if suite else "matrix-rtc"
runtime = Path("/run") / image
runtime.mkdir(exist_ok=True)
keys = data / "secrets"
config = data / "config"
preview = data / "config-effective"
keys.mkdir()
config.mkdir()


def configure(failure=None):
    result = subprocess.run([sys.executable, f"/opt/{image}/configure.py"], capture_output=True, text=True)
    if failure:
        assert result.returncode and failure in result.stderr, result.stderr
    else:
        assert result.returncode == 0, result.stderr


def missing(path):
    saved = path.with_suffix(".saved")
    path.rename(saved)
    configure(str(path))
    assert not path.exists(), path
    saved.rename(path)


def check_managed(filename, conflicts, accepted):
    """Rejected input must not replace the last usable preview or edit the operator's file."""
    path = config / filename
    original = path.read_bytes()
    previous = (preview / filename).read_bytes()
    for override, field in conflicts:
        path.write_text(override)
        configure(field)
        assert path.read_text() == override
        assert (preview / filename).read_bytes() == previous
    path.write_text(accepted)
    configure()
    path.write_bytes(original)


# Exercise the shared parser without seeding a partial installation.
sys.path.insert(0, f"/opt/{image}")
from maintenance import metrics_enabled, schedule

for setting, invalid in (("MATRIX_METRICS", "enabled"), ("MATRIX_BACKUP_TIME", "25:71"),
                         ("MATRIX_BACKUP_KEEP", "0"), ("MATRIX_PENDING_LIMIT", "366")):
    os.environ[setting] = invalid
    try:
        if setting == "MATRIX_METRICS":
            metrics_enabled()
        else:
            schedule()
    except SystemExit as error:
        assert setting in str(error)
    else:
        raise AssertionError(setting)
    finally:
        del os.environ[setting]


if suite:
    os.environ["MATRIX_PROXY_CIDR"] = "192.0.2.1"
    configure()
    examples = Path("/opt/matrix-suite/examples")
    for name in ("synapse.yaml", "mas.yaml", "postgresql.conf", "rtc-registration.yaml",
                 "element-web.yaml", "ketesa.yaml"):
        assert (config / name).read_bytes() == (examples / name).read_bytes(), name
    assert not (config / "sable.yaml").exists()
    local = json.loads((runtime / "mas.json").read_text())
    assert local["passwords"]["enabled"] is True and "upstream_oauth2" not in local
    from unittest.mock import patch
    from migration import syn2mas
    from preflight import classify
    import yaml
    old = {"pages/index.html": "old", "components/idp_brand.html": "brand", "removed": "a"}
    new = {"pages/index.html": "new", "components/idp_brand.html": "brand", "missing": "x"}
    result = dict(classify(old, new, {"pages/index.html": "custom", "components/idp_brand.html": "custom"}))
    assert result == {"pages/index.html": "Conflicting edits", "components/idp_brand.html": "Local edit",
                      "removed": "Retired upstream", "missing": "Missing upstream template"}
    assert dict(classify(old, new, old))["pages/index.html"] == "Upstream only"
    assert dict(classify(old, new, new))["pages/index.html"] == "Matches upstream"
    syn_list = json.loads((runtime / "synapse.json").read_text())["listeners"]
    for service, overrides in (("mas", {"http": {"listeners": local["http"]["listeners"]}}),
                               ("synapse", {"listeners": syn_list})):
        (config / (service + ".yaml")).write_text(yaml.safe_dump(overrides))
    os.environ.update(MATRIX_METRICS="true", MATRIX_ELEMENT_CALL="exclusive")
    configure()
    report = json.loads((runtime / "settings-report.json").read_text())
    assert {r[0] for r in report["rows"] if r[-1]} >= {"MAS metrics 9091", "Synapse metrics 9090"}
    assert json.loads((runtime / "element.json").read_text())["element_call"]["use_exclusively"]
    (config / "synapse.yaml").write_text("enable_metrics: false")
    (config / "mas.yaml").write_text("telemetry: {metrics: {exporter: disabled}}")
    configure()
    report = json.loads((runtime / "settings-report.json").read_text())
    sources = {r[0]: r[3] for r in report["rows"] if r[-1]}
    assert sources["Synapse metrics 9090"] == "synapse.yaml"
    assert sources["MAS metrics 9091"] == "mas.yaml"
    for service in ("mas", "synapse"):
        (config / (service + ".yaml")).write_bytes((examples / (service + ".yaml")).read_bytes())
    configure()
    assert not any(r[-1] for r in json.loads((runtime / "settings-report.json").read_text())["rows"])
    del os.environ["MATRIX_METRICS"], os.environ["MATRIX_ELEMENT_CALL"]
    (config / "support.yaml").write_text("contacts: [{role: m.role.admin}]")
    configure("Invalid public contact")
    (config / "support.yaml").write_text("")

    for code, mode, accepted in ((10, "--accept-warnings", False), (10, "--dry-run", False),
                                 (11, "synapse", False), (11, "--dry-run", True),
                                 (11, "--accept-warnings", True), (1, "synapse", False)):
        with patch("migration.subprocess.run") as run:
            run.return_value.returncode = code
            try:
                syn2mas("test", mode)
            except SystemExit:
                assert not accepted and run.call_count == 1
            else:
                assert accepted and run.call_count == 2
                assert ("--dry-run" in run.call_args.args[0]) == (mode == "--dry-run")
    # An interrupted first start can retry before initdb or key generation.
    bootstrap = data / ".suite-bootstrap"
    assert bootstrap.is_file()
    initial = (keys / "mas-rsa.pem").read_bytes()
    configure()
    assert (keys / "mas-rsa.pem").read_bytes() == initial
    (data / ".suite-initialized").touch()
    configure("PG_VERSION")
    (data / ".suite-initialized").unlink()
    # Model a legacy installation without the new markers.
    bootstrap.unlink()
    for name in ("postgres/PG_VERSION", "postgres/global/pg_control", "synapse/signing.key"):
        path = data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture")
    synapse_file = config / "synapse.yaml"
    saved = synapse_file.read_bytes()
    os.environ["MATRIX_QR_LOGIN"] = "invalid"
    configure("MATRIX_QR_LOGIN")
    os.environ.update(MATRIX_QR_LOGIN="false", MATRIX_FEDERATION="false")
    synapse_file.write_text("experimental_features: {msc4108_enabled: true}\n"
                            "federation_domain_whitelist: [peer.example]\n"
                            "app_service_config_files: [/data/manual.yaml]\n"
                            "log_config: /data/custom.yaml\n")
    configure()
    merged = json.loads((runtime / "synapse.json").read_text())
    assert merged["experimental_features"]["msc4108_enabled"]
    assert merged["federation_domain_whitelist"] == ["peer.example"]
    assert merged["log_config"] == "/data/custom.yaml"
    assert merged["app_service_config_files"] == ["/data/manual.yaml", str(runtime / "rtc-registration.json")]
    synapse_file.write_bytes(saved)
    del os.environ["MATRIX_QR_LOGIN"], os.environ["MATRIX_FEDERATION"]
    first = data / "appservices/first.yaml"
    second = data / "appservices/second.yaml"
    first.write_text("id: bridge\n")
    configure("Invalid application service")
    first.write_text("id: bridge\nurl: null\nas_token: private\nhs_token: secret\n"
                     "sender_localpart: _bridge\nnamespaces: {}\n")
    second.write_bytes(first.read_bytes())
    configure("Duplicate application service")
    second.unlink()
    manual = data / "manual.yaml"
    manual.write_bytes(first.read_bytes())
    synapse_file.write_text("app_service_config_files: [/data/manual.yaml]")
    configure("Duplicate application service")
    synapse_file.write_bytes(saved)
    manual.unlink()
    first.unlink()
    os.environ["MATRIX_DB_HOST"] = "external"
    configure("migrate export")
    del os.environ["MATRIX_DB_HOST"]
    os.environ["MATRIX_MEDIA_LOCAL_DAYS"] = "0"
    configure("MATRIX_MEDIA_LOCAL_DAYS")
    del os.environ["MATRIX_MEDIA_LOCAL_DAYS"]
    os.environ.update(MATRIX_MEDIA_REMOTE_DAYS="14", MATRIX_S3_BUCKET="smoke-media")
    configure("s3-access-key")
    (keys / "s3-access-key").write_text("private-access")
    (keys / "s3-secret-key").write_text("private-secret")
    configure()
    options = json.loads((runtime / "synapse.json").read_text())
    assert options["media_retention"] == {"remote_media_lifetime": "14d"}
    assert options["media_storage_providers"][0]["config"]["secret_access_key"] == "private-secret"
    assert "private-" not in (preview / "synapse.yaml").read_text()
    del os.environ["MATRIX_MEDIA_REMOTE_DAYS"], os.environ["MATRIX_S3_BUCKET"]
    configure()
    options = json.loads((runtime / "synapse.json").read_text())
    assert "media_retention" not in options and "media_storage_providers" not in options
    missing(data / "synapse/signing.key")
    for name in ("postgres/PG_VERSION", "postgres/global/pg_control", "secrets/mas-encryption",
                 "secrets/mas-rsa.pem", "secrets/rtc-as", "server-name"):
        missing(data / name)
    assert "web-element.conf" in (runtime / "nginx.conf").read_text()
    mas = config / "mas.yaml"
    original = mas.read_bytes()
    provider = "upstream_oauth2:\n  providers:\n    - id: 01KF5QNHKZBS6DVJN4WQMX68AG\n      enabled: false\n"
    mas.write_text("passwords: {enabled: false}\n" + provider)
    configure("no OIDC provider is enabled")
    mas.write_text(provider)
    configure()  # A disabled provider is fine with passwords enabled.
    mas.write_text("passwords: {enabled: false}\n" + provider + "    - id: another\n      enabled: true\n")
    configure()  # An enabled second provider also keeps the sign-in path open.
    mas.write_bytes(original)
    # Delegated domains use the Matrix ID domain for discovery and a separate public URL.
    public = os.environ["MATRIX_PUBLIC_URL"]
    os.environ["MATRIX_PUBLIC_URL"] = "https://web.example.org"
    check_managed("element-web.yaml", [
        ("default_server_config: null", "m.homeserver"),
        ("default_server_config: {m.homeserver: {base_url: https://other.example.org}}", "m.homeserver"),
        ("default_server_config: {m.homeserver: {server_name: other.example.org}}", "m.homeserver"),
        *[(f"{key}: other.example.org", key) for key in (
            "default_server_name", "defaultServerName", "defaultServerConfig", "default_hs_url",
            "defaultHsUrl", "fallback_hs_url", "fallbackHsUrl")],
    ], "default_server_config: {m.identity_server: {base_url: https://id.example.org}}\ndisable_custom_urls: false")
    element = json.loads((runtime / "element.json").read_text())
    assert element["disable_custom_urls"] is False
    assert element["default_server_config"]["m.identity_server"]["base_url"] == "https://id.example.org"
    assert element["default_server_config"]["m.homeserver"] == {
        "server_name": "chat.example.org", "base_url": "https://web.example.org"}
    os.environ["MATRIX_WEB_CLIENT"] = "both"
    configure("MATRIX_WEB_CLIENT")
    os.environ["MATRIX_WEB_CLIENT"] = "sable"
    sable = config / "sable.yaml"
    configure()
    assert sable.read_bytes() == (examples / sable.name).read_bytes()
    delegated = json.loads((runtime / "mas.json").read_text())
    assert delegated["passwords"] == local["passwords"] and "upstream_oauth2" not in delegated
    initial = json.loads((runtime / "sable.json").read_text())
    assert not {"settingsDefaults", "settingsLocked", "auth", "hideUsernamePasswordFields"} & initial.keys()
    check_managed("sable.yaml", [
        ("homeserverList: []", "homeserverList"),
        ("homeserverList: [chat.example.org, other.example.org]", "homeserverList"),
        ("defaultHomeserver: 1", "defaultHomeserver"),
        ("defaultHomeserver: false", "defaultHomeserver"),
        ("defaultHomeserver: null", "defaultHomeserver"),
    ], "homeserverList: [chat.example.org]\ndefaultHomeserver: 0\n"
       "allowCustomHomeservers: true\ndisableAccountSwitcher: true\nsettingsLocked: {language: pt}")
    web = json.loads((runtime / "sable.json").read_text())
    assert web["allowCustomHomeservers"] is True and web["disableAccountSwitcher"] is True
    assert web["settingsLocked"] == {"language": "pt"}
    os.environ["MATRIX_ADMIN_UI"] = "element"
    configure()
    check_managed("element-admin.yaml", [("serverName: web.example.org", "serverName")],
                  "serverName: chat.example.org")
    del os.environ["MATRIX_ADMIN_UI"]
    os.environ["MATRIX_PUBLIC_URL"] = public
    # Enable just a parent and a single preference as an operator would.
    edited = sable.read_text().replace("# settingsDefaults:", "settingsDefaults:")
    edited = edited.replace("#   language: system", "  language: pt", 1)
    sable.write_text(edited)
    configure()
    assert json.loads((runtime / "sable.json").read_text())["settingsDefaults"] == {"language": "pt"}
    assert sable.read_text() == edited
    sable.write_text("test: !secret token\n")
    configure("!secret is unavailable")
    sable.write_text("featuredCommunities: {servers: []}\n")
    ui = config / "ketesa.yaml"
    for setting, failure in (("restrictBaseUrl: https://other.example.org", "restrictBaseUrl"),
                             ("wellKnownDiscovery: true", "wellKnownDiscovery"),
                             ("menu: !secret token", "!secret is unavailable")):
        ui.write_text(setting)
        configure(failure)
    ui.write_text("instance: {name: Test}\n")
    for mode in ("none", "element", "ketesa"):
        os.environ["MATRIX_ADMIN_UI"] = mode
        configure()
        assert f"admin-{mode}.conf" in (runtime / "nginx.conf").read_text()
        assert ui.read_text() == "instance: {name: Test}\n"
        subprocess.run(["nginx", "-t", "-c", str(runtime / "nginx.conf")], check=True)
        assert "web-sable.conf" in (runtime / "nginx.conf").read_text()
    web = json.loads((runtime / "sable.json").read_text())
    assert web["homeserverList"] == ["chat.example.org"] and web["defaultHomeserver"] == 0
    assert web["allowCustomHomeservers"] is False and web["featuredCommunities"]["servers"] == []
    del os.environ["MATRIX_WEB_CLIENT"]
    configure()
    assert sable.read_text() == "featuredCommunities: {servers: []}\n"
    assert not (preview / "sable.yaml").exists()
    assert (config / "element-admin.yaml").read_bytes() == (examples / "element-admin.yaml").read_bytes()
    assert "Test" in (runtime / "ketesa-instance.json").read_text()
    os.environ["MATRIX_ADMIN_UI"] = "both"
    configure("MATRIX_ADMIN_UI")
    del os.environ["MATRIX_ADMIN_UI"]
    override = data / "config-admin/nginx.conf"
    override.write_bytes((preview / "nginx.conf").read_bytes())
    configure("@TRUST@")
    override.write_bytes((preview / "nginx.conf.template").read_bytes())
    template = override.read_text()
    override.write_text(template.replace("@WEB_CLIENT@", "element"))
    configure()
    os.environ["MATRIX_WEB_CLIENT"] = "sable"
    configure("@WEB_CLIENT@")
    override.write_text(template)
    os.environ["MATRIX_PROXY_CIDR"] = "192.0.2.2"
    configure()
    rendered = (runtime / "nginx.conf").read_text()
    assert "192.0.2.2/32" in rendered and "192.0.2.1" not in rendered
else:
    for name in ("rtc-as", "rtc-hs"):
        (keys / name).write_text("dummy")
    (config / "rtc-auth.yaml").write_text("LIVEKIT_REDIS_URL: redis://user:dummy@redis.example.org:6379\n")
    configure()
    report = preview / "rtc-auth.yaml"
    assert report.stat().st_mode & 0o777 == 0o600
    assert "dummy" not in report.read_text() and "dummy" in (runtime / "rtc-env").read_text()
    from unittest.mock import patch
    import calls
    for sequence, status in [([(1, 2), (1, 3), (0, 0)], 0), ([(1, 1)], 2), ([None], 3)]:
        with patch.object(calls, "query", side_effect=sequence), patch.object(calls.time, "sleep"):
            try:
                calls.calls("10" if len(sequence) > 1 else "0")
                assert not status
            except SystemExit as exc:
                assert status == exc.code
    os.environ["MATRIX_RTC_DRAIN_SECONDS"] = "120"
    configure()
    assert "priority=40\nstopwaitsecs=120" in (runtime / "supervisord.conf").read_text()
    del os.environ["MATRIX_RTC_DRAIN_SECONDS"]
    os.environ["MATRIX_EMBEDDED_TURN"] = "tls"
    configure("turn.crt")
    os.environ["MATRIX_EMBEDDED_TURN"] = "udp"
    configure()
    options = json.loads((runtime / "livekit.json").read_text())
    assert options["turn"]["udp_port"] == 3478 and options["bind_addresses"] == ["127.0.0.1"]
    os.environ["MATRIX_RTC_NODE_IP"] = "192.0.2.3"
    override = config / "livekit.yaml"
    override.write_text("turn: {allow_restricted_peer_cidrs: [192.0.2.0/24]}")
    configure("Embedded TURN conflicts")
    override.write_text("turn: {allow_restricted_peer_cidrs: [192.0.2.3/32]}")
    configure()
    override.write_text("{}")
    del os.environ["MATRIX_RTC_NODE_IP"]
    os.environ.update(MATRIX_TURN_HOST="turn.example.org", MATRIX_TURN_UDP_PORT="3478")
    configure("Choose external")
    del os.environ["MATRIX_EMBEDDED_TURN"], os.environ["MATRIX_TURN_HOST"], os.environ["MATRIX_TURN_UDP_PORT"]
    configure()
    assert "turn" not in json.loads((runtime / "livekit.json").read_text())
    missing(keys / "livekit-api")
print(image, "configuration checks passed")
