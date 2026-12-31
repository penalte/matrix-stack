"""Launch a trusted candidate with the installed configuration and read-only mounts."""
import argparse
import json
import os
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("container", help="existing suite or RTC container")
    parser.add_argument("image", help="candidate image including version or digest")
    parser.add_argument("--strict", action="store_true", help="reject conflicting settings or missing Docker mappings")
    parser.add_argument("--wait-calls", type=int, help="check the running RTC before and after preflight")
    args = parser.parse_args()
    if args.wait_calls is not None and not 0 <= args.wait_calls <= 3600:
        parser.error("--wait-calls requires 0 to 3600 seconds")
    if args.image.startswith("-"):
        parser.error("supply a candidate image")
    info, = json.loads(subprocess.check_output(["docker", "container", "inspect", "--", args.container]))
    mounts = {m["Destination"]: m for m in info["Mounts"]}
    if "/data" not in mounts or any(p.startswith("/data/") for p in mounts):
        parser.error("expected a single /data mount with no nested mounts")
    command = ["docker", "run", "--rm", "--network", "none", "--tmpfs", "/data", "--tmpfs", "/run",
               "--entrypoint", "matrixctl"]
    for path, target in (("/data", "/source"), ("/backup", "/backup"), ("/offsite", "/offsite")):
        if path not in mounts:
            continue
        mount = mounts[path]
        kind = mount["Type"]
        if kind not in ("volume", "bind"):
            parser.error(f"unsupported mount type for {path}")
        src = mount["Name"] if kind == "volume" else mount["Source"]
        if "," in src or '"' in src:
            parser.error("use the manual preflight command for unusual mount paths")
        command += ["--mount", f"type={kind},source={src},target={target},readonly"]
    env = os.environ.copy()
    for setting in info["Config"]["Env"]:
        name, _, value = setting.partition("=")
        if name.startswith("MATRIX_") or name in ("PUID", "PGID", "TZ"):
            env[name] = value
            command += ["-e", name]
    def idle(seconds):
        rc = subprocess.run(["docker", "exec", args.container, "matrixctl", "calls", "--wait", str(seconds)]).returncode
        if rc:
            raise SystemExit(rc)

    if args.wait_calls is not None:
        idle(args.wait_calls)
    command.extend([args.image, "preflight"])
    if args.strict:
        command.append("--strict")
    result = subprocess.run(command, env=env)
    if result.returncode:
        raise SystemExit(result.returncode)
    if info["HostConfig"]["NetworkMode"] != "host":
        ports = info["NetworkSettings"].get("Ports") or {}
        needed = {"8080/tcp"}
        rtc = "/opt/matrix-rtc/entrypoint" in (info["Config"]["Entrypoint"] or [])
        deployed = dict(item.split("=", 1) for item in info["Config"]["Env"] if "=" in item)
        if deployed.get("MATRIX_METRICS") == "true":
            needed.update(["9092/tcp"] if rtc else ["9090/tcp", "9091/tcp"])
        if rtc:
            needed.update(["30001/tcp", "30002/udp"])
            turn = deployed.get("MATRIX_EMBEDDED_TURN")
            if turn in ("udp", "both"):
                needed.add("3478/udp")
            if turn in ("tls", "both"):
                needed.add("5349/tcp")
        for port in sorted(needed):
            print("Docker", port, ports.get(port) or "internal only")
        if rtc:
            drain = int(deployed.get("MATRIX_RTC_DRAIN_SECONDS") or "0")
            budget = info["Config"].get("StopTimeout") or 10
            print("Docker stop timeout in seconds", budget, "LiveKit drain", drain or "default")
            if drain and budget < drain + 30:
                print("Warning: allow at least 30 seconds beyond the LiveKit wait for other services")
                if args.strict:
                    raise SystemExit("Insufficient Docker stop timeout")
        if args.strict and any(not ports.get(p) for p in needed):
            raise SystemExit("Missing host mappings. Review private Docker networks separately.")
    if args.wait_calls is not None:
        idle(0)


if __name__ == "__main__":
    main()
