"""Compare fresh Trivy findings against vulnerability IDs recorded at release."""
import json
from pathlib import Path
import re
import sys


def review(bom, report):
    known = {item["id"] for item in bom.get("vulnerabilities", [])}
    if not bom.get("components") or not report.get("Results"):
        raise ValueError("Incomplete SBOM or scan report")
    findings = [item for result in report["Results"] for item in result.get("Vulnerabilities", [])]
    new = {item["VulnerabilityID"] for item in findings} - known
    fixed = {item["VulnerabilityID"] for item in findings if item.get("FixedVersion")}
    return new, fixed, len(findings)


def main():
    alert = False
    for role in ("matrix-suite", "matrix-rtc"):
        bom = json.loads(Path("release", role + ".cdx.json").read_text())
        report = json.loads(Path("reports", role + ".json").read_text())
        new, fixed, total = review(bom, report)
        print(f"### {role}\n\n{total} high or critical package findings. "
              f"{len(fixed)} advisory IDs with a listed fix. {len(new)} new advisory IDs since release.\n")
        for label, ids in (("New", new), ("Fix available", fixed)):
            for ident in sorted(ids):
                if re.fullmatch(r"[a-zA-Z0-9._-]+", ident):
                    print(f"- {label} · {ident}")
        alert |= bool(new)
    if alert:
        sys.exit("New high or critical advisory IDs detected. Review the scan artifacts.")


if __name__ == "__main__":
    main()
