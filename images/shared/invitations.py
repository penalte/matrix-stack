"""MAS CLI issuance and loopback Admin API. Never display existing invitation codes."""
import argparse
import getpass
import http.client
import json
import os
import re
import sys
import urllib.parse


def positive(text):
    if not text.isdecimal() or not 1 <= int(text) <= 2147483647:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return text


def manage(args, config):
    parser = argparse.ArgumentParser(prog="matrixctl tokens")
    actions = parser.add_subparsers(dest="action", required=True)
    issue = actions.add_parser("create")
    issue.add_argument("--usage-limit", default="1", type=positive)
    issue.add_argument("--expires-in", default="86400", type=positive)
    actions.add_parser("list")
    actions.add_parser("revoke").add_argument("id")
    options = parser.parse_args(args)
    if options.action == "create":
        os.execvp("mas-cli", ["mas-cli", "manage", "issue-user-registration-token", *config,
                              "--usage-limit", options.usage_limit, "--expires-in", options.expires_in])
    revoke = options.action == "revoke"
    if revoke and not re.fullmatch("[0-9A-HJKMNP-TV-Z]{26}", options.id):
        parser.error("expected a MAS registration token ID")
    auth = getpass.getpass("MAS admin access token: ") if sys.stdin.isatty() else sys.stdin.readline().strip()
    if not auth:
        raise SystemExit("Supply an authorized MAS admin access token on stdin")
    base = "/auth/api/admin/v1/user-registration-tokens"
    path = f"{base}/{options.id}/revoke" if revoke else base
    while True:
        client = http.client.HTTPConnection("127.0.0.1", 8091, timeout=10)
        try:
            client.request("POST" if revoke else "GET", path, headers={"Authorization": "Bearer " + auth})
            result = client.getresponse()
            if result.status not in (200, 204):
                raise SystemExit(f"MAS Admin API returned HTTP {result.status}")
            if revoke:
                print("Revoked", options.id)
                return
            data = json.load(result)
        finally:
            client.close()
        for item in data["data"]:
            fields = item["attributes"]
            print(json.dumps({"id": item["id"], **{key: fields.get(key) for key in
                  ("valid", "usage_limit", "times_used", "expires_at", "revoked_at")}}))
        link = data.get("links", {}).get("next")
        if not link:
            return
        path = base + "?" + urllib.parse.urlsplit(link).query
