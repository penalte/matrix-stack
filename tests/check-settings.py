"""Configuration regression tests, run only in fresh disposable containers."""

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


if suite:
    os.environ["MATRIX_PROXY_CIDR"] = "192.0.2.1"
    configure()
    # Model a legacy installation without the new markers.
    for name in ("postgres/PG_VERSION", "postgres/global/pg_control", "synapse/signing.key"):
        path = data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture")
    missing(data / "synapse/signing.key")
    for name in ("postgres/PG_VERSION", "postgres/global/pg_control", "secrets/mas-encryption",
                 "secrets/mas-rsa.pem", "secrets/rtc-as", "server-name"):
        missing(data / name)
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
    assert "Test" in (runtime / "ketesa-instance.json").read_text()
    os.environ["MATRIX_ADMIN_UI"] = "both"
    configure("MATRIX_ADMIN_UI")
    del os.environ["MATRIX_ADMIN_UI"]
    override = data / "config-admin/nginx.conf"
    override.write_bytes((preview / "nginx.conf").read_bytes())
    configure("@TRUST@")
    override.write_bytes((preview / "nginx.conf.template").read_bytes())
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
    missing(keys / "livekit-api")
print(image, "configuration checks passed")
