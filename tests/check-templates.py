"""Validate the Unraid Docker Manager templates against each image's contract.

Run from the repository root: python3 tests/check-templates.py
"""

import re
import xml.etree.ElementTree as ET


IMAGES = {
    "matrix-suite": {
        "ports": {("8080", "tcp")},
        "required": {"MATRIX_SERVER_NAME", "MATRIX_PUBLIC_URL", "PUID", "PGID"},
    },
    "matrix-rtc": {
        "ports": {("8080", "tcp"), ("30001", "tcp"), ("30002", "udp")},
        "required": {"MATRIX_SERVER_NAME", "MATRIX_PUBLIC_URL", "MATRIX_RTC_URL", "PUID", "PGID"},
    },
}

versions = set()
for name, expected in IMAGES.items():
    root = ET.parse(f"templates/{name}.xml").getroot()
    assert root.tag == "Container" and root.get("version") == "2", name
    assert root.findtext("Name") == name, name
    repository = re.fullmatch(rf"ghcr\.io/penalte/{name}:([0-9]+\.[0-9]+\.[0-9]+)", root.findtext("Repository", ""))
    assert repository, f"{name}: the repository must pin a release tag"
    versions.add(repository[1])
    assert root.findtext("Icon", "").startswith("https://") and root.findtext("Category"), name
    assert root.findtext("Network") == "bridge" and root.findtext("Privileged") == "false", name
    assert {"--stop-timeout=60", "--restart=unless-stopped"} <= set(root.findtext("ExtraParams", "").split()), name

    configs = root.findall("Config")
    targets = [item.get("Target") for item in configs]
    assert len(targets) == len(set(targets)), f"{name}: duplicate targets"
    for item in configs:
        assert item.get("Type") in ("Path", "Port", "Variable"), f"{name}: {item.get('Target')}"
        assert item.get("Display") in ("always", "advanced"), f"{name}: {item.get('Target')}"
    ports = {(item.get("Target"), item.get("Mode")) for item in configs if item.get("Type") == "Port"}
    assert ports == expected["ports"], f"{name}: ports {sorted(ports)}"
    paths = {(item.get("Target"), item.get("Mode")) for item in configs if item.get("Type") == "Path"}
    assert paths == {("/data", "rw")}, f"{name}: paths {sorted(paths)}"
    required = {item.get("Target") for item in configs if item.get("Required") == "true"}
    assert expected["required"] <= required, f"{name}: missing {sorted(expected['required'] - required)}"
    defaults = {item.get("Target"): item.get("Default") for item in configs}
    assert (defaults["PUID"], defaults["PGID"]) == ("99", "100"), name

assert len(versions) == 1, f"The templates pin different releases: {sorted(versions)}"
print(f"Unraid templates are valid and pin release {versions.pop()}")
