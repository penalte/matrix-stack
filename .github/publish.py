"""Publish a matched pair from tested local images, or move latest to a released pair."""

from dataclasses import dataclass, field
import json
import os
import re
import subprocess
import sys

IMAGES = ("matrix-suite", "matrix-rtc")


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


@dataclass(frozen=True)
class Image:
    # Docker can push only the locally available manifest from a multi-platform
    # index. Compare the amd64 digest but tag the locally addressable parent.
    digest: str
    local_id: str = field(compare=False)


def image_id(ref):
    info = json.loads(docker("image", "inspect", ref))[0]
    media = info.get("Descriptor", {}).get("mediaType", "")
    digest = info["Id"]
    if "index" in media or "manifest.list" in media:
        digest = docker("image", "inspect", "--platform", "linux/amd64", "--format", "{{.Id}}", ref)
    return Image(digest, info["Id"])


def platforms(index):
    """Reject duplicate or unrelated image children, allowing BuildKit attestations."""
    children = {}
    for entry in index["manifests"]:
        platform = entry["platform"]
        if (platform["os"] == platform["architecture"] == "unknown" and
                entry.get("annotations", {}).get("vnd.docker.reference.type") == "attestation-manifest"):
            continue
        arch = platform["architecture"]
        if platform["os"] != "linux" or arch not in ARCHITECTURES or arch in children:
            raise RuntimeError("Unexpected or duplicate platform in registry index")
        children[arch] = entry["digest"]
    return children


ARCHITECTURES = ("amd64", "arm64")


def verify_index(index, expected, fetch):
    """Read-only readiness check for a future two-platform candidate."""
    children = platforms(index)
    if set(children) != set(ARCHITECTURES) or set(expected) != set(ARCHITECTURES):
        raise RuntimeError("Expected both native builds")
    for arch, digest in children.items():
        if fetch(digest)["config"]["digest"] != expected[arch]:
            raise RuntimeError(f"Unverified {arch} child")


def remote(ref):
    result = subprocess.run(["docker", "pull", "--quiet", ref], capture_output=True, text=True)
    if result.returncode:
        if re.search(r"manifest unknown|name unknown|no such manifest|: not found\s*$",
                     result.stderr, re.IGNORECASE):
            return None
        raise RuntimeError(result.stderr)
    raw = json.loads(docker("buildx", "imagetools", "inspect", "--raw", ref))
    if "manifests" in raw and set(platforms(raw)) != {"amd64"}:
        raise RuntimeError("Refusing to flatten a multi-platform release with the AMD64 publisher")
    return image_id(ref)


def push(source, target):
    docker("tag", source.local_id, target)
    if source.digest == source.local_id:
        docker("push", target)
    else:
        docker("push", "--platform", "linux/amd64", target)
    if remote(target) != source:
        raise RuntimeError(f"Image verification failed for {target}")


def publish(registry, version, revision=None):
    if (version or not revision) and not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected an X.Y.Z release version")
    repos = {image: f"{registry}/{image}" for image in IMAGES}
    released = {repo: remote(f"{repo}:{version}") for repo in repos.values()} if version else {}
    if revision:
        sources = {repo: image_id(f"{image}:ci") for image, repo in repos.items()}
        for repo, existing in released.items():
            if existing and existing != sources[repo]:
                raise RuntimeError(f"Refusing to overwrite {repo}:{version} with a different image")
        # A retry of the same artifact can finish a partial release.
        for repo, existing in released.items():
            if not existing:
                push(sources[repo], f"{repo}:{version}")
        tags = [revision, "edge"] + (["latest"] if version else [])
    else:
        if not all(released.values()):
            raise RuntimeError("Both released images must exist before moving latest")
        sources = released
        tags = ["latest"]

    for tag in tags:
        targets = {f"{repo}:{tag}": source for repo, source in sources.items()}
        previous = {ref: remote(ref) for ref in targets}
        changed = []
        try:
            for ref, source in targets.items():
                if previous[ref] != source:
                    changed.append(ref)
                    push(source, ref)
        except Exception:
            # A push may have succeeded even if its verification failed.
            for ref in reversed(changed):
                if not previous[ref]:
                    print(f"No prior {ref} to restore. Retry this job.", file=sys.stderr)
                    continue
                try:
                    push(previous[ref], ref)
                except Exception as error:
                    print(f"Rollback failed for {ref}: {error}", file=sys.stderr)
            raise


if __name__ == "__main__":
    owner = os.environ["GITHUB_REPOSITORY_OWNER"].lower()
    publish(f"ghcr.io/{owner}", os.environ["RELEASE_VERSION"],
            None if sys.argv[1:] == ["--latest"] else os.environ["GITHUB_SHA"])
