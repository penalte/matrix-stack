"""Launch a trusted candidate with the installed configuration and read-only mounts."""
import argparse
import json
import os
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("container", help="existing suite or RTC container")
    parser.add_argument("image", help="candidate image including version or digest")
    args = parser.parse_args()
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
    command.extend([args.image, "preflight"])
    raise SystemExit(subprocess.run(command, env=env).returncode)


if __name__ == "__main__":
    main()
