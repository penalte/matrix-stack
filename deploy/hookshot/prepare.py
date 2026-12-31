"""Create a private static inbound hook for one room. Run once with Python and OpenSSL."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("domain", help="MATRIX_SERVER_NAME")
    parser.add_argument("room", help="room ID, not alias")
    parser.add_argument("operator", help="full Matrix ID of one local operator")
    args = parser.parse_args()
    domain = args.domain
    if (not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", domain) or not re.fullmatch(r"![^\s]+", args.room)
            or not re.fullmatch(r"@[a-z0-9._=/+-]+:" + re.escape(domain), args.operator)):
        parser.error("Supply the local domain, a room ID and a local user ID")
    os.umask(0o077)
    directory = args.directory
    directory.mkdir(mode=0o700)
    subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:4096",
                    "-out", directory / "passkey.pem"], stderr=subprocess.DEVNULL, check=True)
    identifier = secrets.token_hex(32)
    registration = {
        "id": "matrix-hookshot", "url": "http://hookshot:9993", "sender_localpart": "hookshot",
        "as_token": secrets.token_hex(32), "hs_token": secrets.token_hex(32), "rate_limited": False,
        "namespaces": {"rooms": [], "aliases": [], "users": [
            {"regex": "^@hookshot:" + re.escape(domain) + "$", "exclusive": True},
            {"regex": "^@_webhooks_.*:" + re.escape(domain) + "$", "exclusive": True},
        ]},
    }
    config = {
        "bridge": {"domain": domain, "url": "http://matrix-suite:8080", "port": 9993, "bindAddress": "0.0.0.0"},
        "passFile": "/data/passkey.pem",
        "listeners": [{"port": 9000, "bindAddress": "0.0.0.0", "resources": ["webhooks"]}],
        "permissions": [{"actor": args.operator, "services": [{"service": "generic", "level": "login"}]}],
        "generic": {"enabled": True, "outbound": False, "allowJsTransformationFunctions": False,
                    "enableHttpGet": False, "includeHookBody": False, "urlPrefix": "http://127.0.0.1:19000/webhook/"},
        "connections": [{"connectionType": "uk.half-shot.matrix-hookshot.generic.hook",
                         "stateKey": identifier, "roomId": args.room,
                         "state": {"name": "Local notifications", "waitForComplete": True, "includeHookBody": False}}],
    }
    for name, value in (("config.yml", config), ("registration.yml", registration)):
        with (directory / name).open("x") as stream:
            json.dump(value, stream, indent=2)


if __name__ == "__main__":
    main()
