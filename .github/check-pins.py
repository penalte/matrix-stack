"""Read-only review of same-tag container rebuilds and pinned dependencies."""
import json
from pathlib import Path
import re
import subprocess
import sys
import urllib.request


def query(*args):
    return subprocess.check_output(args, text=True, timeout=90).strip()


def inspect(ref):
    return query("docker", "buildx", "imagetools", "inspect", ref,
                 "--format", "{{.Manifest.Digest}}")


def checks():
    pins = set()
    for path in [*Path("images").glob("*/Dockerfile"), Path(".github/scan.sh")]:
        for line in path.read_text().splitlines():
            if "@sha256:" in line:
                ref, digest = re.search(r"([\w./-]+:[\w.-]+)@(sha256:[a-f0-9]{64})", line).groups()
                pins.add((ref, digest))
    for ref, digest in sorted(pins):
        yield ref, digest, lambda ref=ref: inspect(ref)
    for name, repo in [("restic/restic", "restic/restic"), ("aquasec/trivy", "aquasecurity/trivy")]:
        version, = {ref.split(":")[1] for ref, _ in pins if ref.startswith(name + ":")}
        yield name, version, lambda repo=repo: query(
            "gh", "api", f"repos/{repo}/releases/latest", "--jq", ".tag_name").removeprefix("v")
    for path in sorted(Path("images/matrix-suite/build").glob("*requirements.txt")):
        for line in path.read_text().splitlines():
            if line.strip() and not line.startswith("#"):
                name, version = line.split()[0].split("==")
                hashes = set(re.findall(r"--hash=sha256:([a-f0-9]{64})", line))
                yield name, version, lambda n=name, v=version, h=hashes: pypi(n, v, h)


def pypi(name, version, hashes):
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/json", timeout=30) as response:
        data = json.load(response)
    published = {entry["digests"]["sha256"] for entry in data["releases"][version] if not entry["yanked"]}
    if not hashes or not hashes <= published:
        raise ValueError("unavailable or yanked hash")
    return data["info"]["version"]


def main():
    failed = False
    print("## Dependency review\n")
    for name, current, lookup in checks():
        try:
            latest = lookup()
            if not re.fullmatch(r"sha256:[0-9a-f]{64}" if current.startswith("sha256:")
                                else r"[0-9][0-9A-Za-z.+_-]*", latest):
                raise ValueError("invalid upstream response")
            change = "unchanged" if current == latest else f"**review** \u2192 `{latest}`"
            print(f"- `{name}` `{current}` {change}")
        except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
            print(f"- **Unable to verify** {name} ({type(error).__name__})")
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
