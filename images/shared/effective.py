"""Record only allow-listed facts, while both defaults and final overrides are available."""
import ipaddress
import json
import os
from pathlib import Path
import re

from settings import RESOLVED, write


def binds(items):
    result = []
    for host, port in items:
        try:
            ip = str(ipaddress.ip_address(host))
        except ValueError:
            ip = "custom"
        result.append(f"{ip}:{port if type(port) is int else 'custom'}")
    return sorted(result)


def record(run, nginx):
    rows = []
    def add(key, expected, actual, source="generated", conflict=None):
        rows.append([key, expected, actual, source, expected != actual if conflict is None else conflict])

    def supplied(override, path):
        for key in path.split("."):
            if not isinstance(override, dict) or key not in override:
                return False
            override = override[key]
        return True

    def compare(file, path, project, label=None, enforce=True, related=()):
        before, override, after = RESOLVED[file]
        custom = any(supplied(override, key) for key in (path, *related))
        try:
            expected, actual = project(before), project(after)
        except (TypeError, AttributeError, KeyError, ValueError):
            expected, actual = "generated", "custom"
        add(label or path, expected, actual, file if custom else "generated",
            enforce and expected != actual)

    suite = run.name == "matrix-suite"
    source = "config-admin/nginx.conf" if Path("/data/config-admin/nginx.conf").exists() else "generated"
    add("HTTP", [8080], sorted(set(map(int, re.findall(r"^\s*listen\s+(?:[^;\s]+:)?(\d+)\b", nginx, re.M)))), source)
    if suite:
        syn = "synapse.yaml"
        mas = "mas.yaml"
        compare(syn, "listeners", lambda c: binds((host, item.get("port")) for item in c["listeners"]
                for host in item.get("bind_addresses", ["custom"])), "Synapse binds")
        compare(mas, "http.listeners", lambda c: binds((item.get("host"), item.get("port"))
                for line in c["http"]["listeners"] for item in line.get("binds", [])), "MAS binds")
        compare(syn, "listeners", lambda c: bool(c.get("enable_metrics") and
                any(l.get("type") == "metrics" and l.get("port") == 9090 for l in c["listeners"])),
                "Synapse metrics 9090", related=("enable_metrics",))
        compare(mas, "http.listeners", lambda c: bool(
                c.get("telemetry", {}).get("metrics", {}).get("exporter") == "prometheus" and
                any(any(b.get("port") == 9091 for b in l.get("binds", [])) and
                    any(r.get("name") == "prometheus" for r in l.get("resources", []))
                    for l in c["http"]["listeners"])), "MAS metrics 9091", related=("telemetry.metrics.exporter",))
        compare(syn, "experimental_features.msc4108_enabled",
                lambda c: bool(c["experimental_features"].get("msc4108_enabled")), "QR login",
                os.getenv("MATRIX_QR_LOGIN", "inherit") in ("true", "false"))
        compare(syn, "federation_domain_whitelist",
                lambda c: "open" if c.get("federation_domain_whitelist") is None else
                ("restricted" if c["federation_domain_whitelist"] else "closed"), "Federation policy",
                os.getenv("MATRIX_FEDERATION", "inherit") in ("true", "false"))
        for key in ("matrix_rtc", "turn_uris", "media_storage_providers", "media_retention", "database"):
            before = RESOLVED[syn][0]
            compare(syn, key, lambda c: "off" if not c.get(key) else
                    ("configured" if c.get(key) == before.get(key) else "custom"), key,
                    bool(before.get(key)))
        web = os.getenv("MATRIX_WEB_CLIENT", "element")
        admin = os.getenv("MATRIX_ADMIN_UI", "ketesa")
        for label, selected, pattern in [("web", web, "web-{}.conf"), ("admin", admin, "admin-{}.conf")]:
            add(label, selected, selected if pattern.format(selected) in nginx else "custom", source)
        if RESOLVED["support.yaml"][2]:
            add("Support discovery", True, "/.well-known/matrix/support" in nginx, source)
        exclusive = os.getenv("MATRIX_ELEMENT_CALL") == "exclusive"
        call = RESOLVED.get("element-web.yaml", ({}, {}, {}))[2].get("element_call") or {}
        if exclusive or isinstance(call, dict) and call.get("use_exclusively"):
            enabled = bool(isinstance(call, dict) and call.get("use_exclusively") and not call.get("disable")
                           and (RESOLVED[syn][2].get("matrix_rtc") or {}).get("transports"))
            add("Exclusive Element Call with RTC", True, enabled, "element-web.yaml / synapse.yaml")
        auth = RESOLVED[mas][2]
        methods = ["password"] if auth.get("passwords", {}).get("enabled", True) else []
        if any(isinstance(p, dict) and p.get("enabled", True) for p in
               (auth.get("upstream_oauth2") or {}).get("providers") or []):
            methods.append("OIDC")
        summary = f"Web {web}, admin {admin}, sign-in {' + '.join(methods)}, RTC " + (
            "configured" if RESOLVED[syn][2].get("matrix_rtc") else "off")
    else:
        lk = "livekit.yaml"
        compare(lk, "bind_addresses", lambda c: binds((h, c["port"]) for h in c["bind_addresses"]), "LiveKit binds")
        for key in ("tcp_port", "udp_port"):
            compare(lk, "rtc." + key, lambda c: c["rtc"][key] if type(c["rtc"][key]) is int else "custom")
        compare(lk, "rtc.turn_servers", lambda c: bool(c["rtc"].get("turn_servers")), "External TURN")
        compare(lk, "turn", lambda c: bool((c.get("turn") or {}).get("enabled")), "Embedded TURN")
        for key in ("prometheus", "rtc"):
            before = RESOLVED[lk][0]
            compare(lk, key, lambda c: "off" if not c.get(key) else
                    ("configured" if c[key] == before.get(key) else "custom"),
                    enforce=key != "rtc" or bool(before["rtc"].get("turn_servers")))
        compare("rtc-auth.yaml", "LIVEKIT_URL", lambda c: c["LIVEKIT_URL"] == RESOLVED["rtc-auth.yaml"][0]["LIVEKIT_URL"],
                "RTC advertised URL")
        summary = "RTC media " + ", ".join(f"{r[0]} {r[2]}" for r in rows if r[0].endswith("_port"))
    summary += ", proxy HTTP " + str(rows[0][2]) + ", scheduled backups " + (
        "on" if os.getenv("MATRIX_BACKUP_TIME") else "off")
    write(run / "settings-report.json", json.dumps({"summary": summary, "rows": rows}))


def report(run, strict=False, brief=False):
    data = json.loads((run / "settings-report.json").read_text())
    print(data["summary"])
    if not brief:
        print("Setting | requested | effective | source")
    conflicts = False
    for key, requested, effective, source, conflict in data["rows"]:
        if not brief or conflict:
            print(("Warning: " if conflict else "") + key, requested, effective, source, sep=" | ")
        conflicts |= conflict
    if conflicts:
        print("Review overrides in /data/config and /data/config-admin. Listener lists replace generated lists.")
        if strict:
            raise SystemExit("Requested and effective settings differ")
