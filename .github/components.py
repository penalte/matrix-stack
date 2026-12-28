"""Check stable releases. Only validated numeric versions and content hashes enter the patch."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import urllib.request

SUITE = Path("images/matrix-suite/Dockerfile")
RTC = Path("images/matrix-rtc/Dockerfile")
ESS = "26.12.4"
PROJECTS = {
    "Synapse": ("element-hq/synapse", SUITE, "oci.element.io/synapse"),
    "Matrix Authentication Service": ("penalte/matrix-authentication-service", SUITE,
                                      "ghcr.io/penalte/matrix-authentication-service"),
    "Element Web": ("element-hq/element-web", SUITE, "oci.element.io/element-web"),
    "Sable": ("SableClient/sable-next", SUITE, None),
    "Ketesa": ("etkecc/ketesa", SUITE, None),
    "Element Admin": ("element-hq/element-admin", SUITE, None),
    "LiveKit": ("livekit/livekit", RTC, "livekit/livekit-server"),
    "lk-jwt-service": ("element-hq/lk-jwt-service", RTC, None),
    "Upstream MAS": ("element-hq/matrix-authentication-service", None, None),
    "ESS Community": ("element-hq/ess-helm", None, None),
}
FORK = "Matrix Authentication Service"


def latest(repo):
    if repo.startswith("SableClient/"):
        with urllib.request.urlopen(f"https://git.sable.moe/api/v1/repos/{repo}/releases/latest",
                                    timeout=45) as response:
            return json.load(response)
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{repo}/releases/latest"]))


def update(text, repo, image, old, new, tag):
    if image:
        digest = subprocess.check_output(["docker", "buildx", "imagetools", "inspect",
                                          f"{image}:{tag}", "--format", "{{.Manifest.Digest}}"],
                                         text=True).strip()
        assert re.fullmatch("sha256:[0-9a-f]{64}", digest)
        pattern = rf"FROM {re.escape(image)}:v?{re.escape(old)}@sha256:[0-9a-f]{{64}}"
        result, count = re.subn(pattern, f"FROM {image}:{tag}@{digest}", text)
        assert count == 1, repo
        return result
    line, = [s for s in text.splitlines() if s.startswith("ADD --checksum=") and f"/{repo}/" in s]
    url = line.split()[2].replace(old, new)
    assert f"/{tag}" in url and url.startswith("https://")
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=120) as response:
        while chunk := response.read(1024 * 1024):
            digest.update(chunk)
    text = text.replace(line, f"ADD --checksum=sha256:{digest.hexdigest()} {url} {line.split()[3]}")
    if repo == "etkecc/ketesa":
        text = text.replace(f"KETESA_VERSION=v{old}", f"KETESA_VERSION=v{new}")
    return text


def main():
    readme = Path("README.md").read_text()
    versions = dict(re.findall(r"^\| \[([^]]+)\]\([^)]+\) \| ([0-9][^ ]*) \|", readme, re.M))
    versions["Upstream MAS"] = versions[FORK].split("-")[0]
    versions["ESS Community"] = ESS
    changes = []
    errors = []
    for name, (repo, path, image) in PROJECTS.items():
        try:
            old = versions[name]
            release = latest(repo)
            tag = release["tag_name"]
            new = tag.removeprefix("v")
            suffix = r"-penalte\.\d+" if name == FORK else ""
            assert re.fullmatch(r"\d+\.\d+\.\d+" + suffix, new), "unexpected tag"
            def order(version):
                return tuple(map(int, re.findall(r"\d+", version)))
            if order(new) <= order(old):
                print(name, old, "current")
                continue
            security = re.search(r"security|CVE-|GHSA-|vulnerab", release.get("body") or "", re.I)
            host = "git.sable.moe" if name == "Sable" else "github.com"
            note = f"- {name} {old} → [{new}](https://{host}/{repo}/releases/tag/{tag})"
            if security:
                note += " **Review security notes**"
            if path:
                path.write_text(update(path.read_text(), repo, image, old, new, tag))
                line, = [s for s in readme.splitlines() if s.startswith(f"| [{name}]")]
                readme = readme.replace(line, line.replace(old, new))
                for example in Path("docs/examples").glob("*.yaml"):
                    content = example.read_text()
                    prefix = f"## {name} {old} "
                    if content.startswith(prefix):
                        example.write_text(content.replace(prefix, f"## {name} {new} ", 1))
                changes.append(note)
            else:
                note += " (review only)"
            print(note)
        except Exception as error:
            errors.append(f"{name}: {error}")
    if changes:
        Path("README.md").write_text(readme)
        log = Path("CHANGELOG.md")
        log.write_text(log.read_text().replace("## Unreleased", "## Unreleased\n\n### Component updates\n\n"
                                               + "\n".join(changes), 1))
    if errors:
        sys.exit("\n".join(errors))


if __name__ == "__main__":
    main()
