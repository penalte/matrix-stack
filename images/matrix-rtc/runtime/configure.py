"""Generate Matrix RTC's runtime configuration from the environment and /data.

The entrypoint runs this as root before supervisord starts. matrix-rtc provides
calls for a homeserver that runs Matrix Suite: LiveKit carries the media and
lk-jwt-service issues LiveKit tokens to the homeserver's users. The two images
share the application-service tokens that Matrix Suite generates, which the
operator copies to /data/secrets on this host.
"""

import json
from pathlib import Path
import re
import secrets
import shlex

from maintenance import metrics_enabled
from environment import ip_address, origin, require_separate_hosts, server_name, turn_server
from settings import apply_config_owner, prepare_config, prepare_secrets, render_native, require_persisted, resolve, secret, write


RUNTIME = Path("/run/matrix-rtc")
LIVEKIT_KEY = "matrix-rtc"
MEDIA_TCP_PORT = 30001
MEDIA_UDP_PORT = 30002


def runtime_config(name, content, user="root", mode=0o600):
    write(RUNTIME / name, json.dumps(content, indent=2) + "\n", user, mode)


def shared_token(name):
    return secret(name, missing=(
        f"Copy /data/secrets/{name} from matrix-suite to /data/secrets/{name} on this host. "
        "Both images must use the same application-service tokens."
    ))


def main():
    name = server_name()
    homeserver = origin("MATRIX_PUBLIC_URL")
    homeserver_internal = origin("MATRIX_INTERNAL_URL", required=False, internal=True) or homeserver
    rtc = origin("MATRIX_RTC_URL")
    require_separate_hosts(homeserver, rtc)
    node_ip = ip_address("MATRIX_RTC_NODE_IP")
    turn = turn_server()

    prepare_secrets()
    config_owner = prepare_config()
    marker = Path("/data/.rtc-initialized")
    if marker.exists() or Path("/data/config-effective/livekit.yaml").exists():
        require_persisted(Path("/data/secrets/livekit-api"))
    api_secret = secret("livekit-api", secrets.token_hex)
    registration = {"as_token": shared_token("rtc-as"), "hs_token": shared_token("rtc-hs")}

    livekit = {
        "bind_addresses": ["127.0.0.1"], "port": 7880,
        "rtc": {"tcp_port": MEDIA_TCP_PORT, "udp_port": MEDIA_UDP_PORT, "use_external_ip": True},
        "keys": {LIVEKIT_KEY: api_secret},
        "room": {"auto_create": False},
        "webhook": {"api_key": LIVEKIT_KEY, "urls": ["http://127.0.0.1:8090/sfu_webhook"]},
    }
    if metrics_enabled():
        livekit["prometheus"] = {"port": 19092}
    if node_ip:
        livekit["rtc"].update({"node_ip": node_ip, "use_external_ip": False})
    if turn:
        # LiveKit rejects a secret file that other users can read.
        write(RUNTIME / "turn", secret("turn"), "matrix-rtc")
        livekit["rtc"]["turn_servers"] = [
            {"host": turn.host, "port": port, "protocol": protocol, "secret_file": str(RUNTIME / "turn")}
            for protocol, port in turn.relays
        ]
    livekit = resolve("livekit.yaml", livekit)
    runtime_config("livekit.json", livekit, "matrix-rtc")

    # lk-jwt-service reads only the two tokens from its registration file.
    write(RUNTIME / "livekit-key", api_secret, "matrix-rtc-auth")
    runtime_config("registration.json", registration, "matrix-rtc-auth")
    authorizer = resolve("rtc-auth.yaml", {
        "LIVEKIT_JWT_BIND": "127.0.0.1:8090",
        "LIVEKIT_KEY": LIVEKIT_KEY,
        "LIVEKIT_SECRET_FROM_FILE": str(RUNTIME / "livekit-key"),
        "LIVEKIT_AS_REGISTRATION_FILE": str(RUNTIME / "registration.json"),
        "LIVEKIT_HS_SERVER_NAME": name,
        "LIVEKIT_URL": f"{rtc.websocket}/livekit/sfu",
        "LIVEKIT_ROOM_SERVICE_URL": "http://127.0.0.1:7880",
        "LIVEKIT_LOCAL_FEDERATION_URL": homeserver_internal.url,
        "LIVEKIT_CS_API_URL_OVERRIDES": f"{name}={homeserver_internal.url}",
    })
    if any(not re.fullmatch(r"[A-Z_][A-Z0-9_]*", key) or not isinstance(value, str)
           for key, value in authorizer.items()):
        raise SystemExit("rtc-auth.yaml must contain environment variable names and string values")
    write(RUNTIME / "rtc-env", "".join(
        f"export {key}={shlex.quote(value)}\n" for key, value in authorizer.items()
    ), "matrix-rtc-auth")

    nginx = render_native("nginx.conf", "/opt/matrix-rtc/nginx.conf", {"@SCHEME@": rtc.scheme})
    # LiveKit shares bind_addresses between signaling and metrics. Keep both
    # loopback-only and expose just the scrape path through a separate listener.
    metrics = ""
    if metrics_enabled():
        if "include /run/matrix-rtc/metrics.conf;" not in nginx:
            raise SystemExit("Add include /run/matrix-rtc/metrics.conf; to the nginx http block")
        if livekit.get("prometheus", {}).get("port") != 19092:
            raise SystemExit("Use port 19092 in livekit.yaml with MATRIX_METRICS=true")
        metrics = """server {
    listen 9092;
    location = /metrics { proxy_pass http://127.0.0.1:19092/metrics; }
    location / { return 404; }
}
"""
    write(RUNTIME / "metrics.conf", metrics)
    write(RUNTIME / "nginx.conf", nginx)
    write(RUNTIME / "nginx-extra.conf", render_native("nginx-extra.conf", "/opt/matrix-rtc/nginx-extra.conf"))
    write(RUNTIME / "supervisord.conf", render_native("supervisord.conf", "/opt/matrix-rtc/supervisord.conf"))
    apply_config_owner(config_owner)
    write(marker, "1\n", durable=True)


if __name__ == "__main__":
    main()
