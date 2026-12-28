"""Record the running image and stage a verified restore without switching production."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def inspect(kind, name):
    return json.loads(docker(kind, "inspect", "--", name))[0]


def capture(container, folder, role):
    info = inspect("container", container)
    image = inspect("image", info["Image"])
    tag = image["Config"]["Labels"]["org.opencontainers.image.version"]
    manifest = folder / (role + ".json")
    meta = json.loads(manifest.read_text())
    if meta["role"] != role or meta["version"] != tag:
        raise SystemExit("Backup role or version differs from the running container")
    with (folder / (role + ".tar")).open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != meta["sha256"]:
            raise SystemExit("Backup checksum mismatch")
    record = {"role": role, "image": image["Id"], "digests": image.get("RepoDigests") or [],
              "platform": image["Architecture"], "version": tag,
              "manifest": hashlib.sha256(manifest.read_bytes()).hexdigest()}
    with (folder / (role + ".rollback.json")).open("x") as stream:
        json.dump(record, stream, indent=2)
    print("Recorded", role, tag, image["Id"])


def stage(folder, role, target, server):
    record = json.loads((folder / (role + ".rollback.json")).read_text())
    manifest = folder / (role + ".json")
    if record["role"] != role or hashlib.sha256(manifest.read_bytes()).hexdigest() != record["manifest"]:
        raise SystemExit("This backup differs from the recorded rollback point")
    if not target.is_dir() or any(target.iterdir()) or target == folder or target.is_relative_to(folder):
        raise SystemExit("Create a separate empty recovery directory outside the backup")
    if any(c in str(folder) + str(target) for c in (",", '"')):
        raise SystemExit("Use plain directory paths for Docker mounts")
    if json.loads(manifest.read_text()).get("logical") and not server:
        raise SystemExit("Logical restore requires --server-name and stages into local PostgreSQL")
    image = record["image"]
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode:
        if not record["digests"]:
            raise SystemExit("Load the saved image with docker load before staging")
        subprocess.run(["docker", "pull", "--platform", "linux/" + record["platform"],
                        record["digests"][0]], check=True)
    if inspect("image", image)["Id"] != image:
        raise SystemExit("Saved image ID mismatch")
    subprocess.run(["docker", "run", "--rm", "--network", "none", "--entrypoint", "matrixctl",
                    "--mount", f"type=bind,source={folder},target=/backup,readonly",
                    "--mount", f"type=bind,source={target},target=/data",
                    "-e", "MATRIX_SERVER_NAME=" + (server or ""), image, "restore"], check=True)
    print("Staged", role, record["version"], "in", target, "with", image)
    print("Original container unchanged. Use the saved environment when switching volumes.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["matrix-suite", "matrix-rtc"])
    parser.add_argument("backup", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("capture").add_argument("container")
    recover = actions.add_parser("stage")
    recover.add_argument("target", type=Path)
    recover.add_argument("--server-name")
    args = parser.parse_args()
    folder = args.backup.resolve(strict=True)
    if args.action == "capture":
        capture(args.container, folder, args.role)
    else:
        stage(folder, args.role, args.target.resolve(strict=True), args.server_name)


if __name__ == "__main__":
    main()
