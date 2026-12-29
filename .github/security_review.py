"""Classify each Trivy package finding and compare like-for-like release inventories."""
import argparse
import json
from pathlib import Path
import re
import sys


def classify(report):
    if not report.get("Results"):
        raise ValueError("Missing scanner results")
    rows = set()
    for result in report["Results"]:
        for item in result.get("Vulnerabilities", []):
            if item["Severity"] in ("HIGH", "CRITICAL"):
                # OS target strings include the scan source (tar path versus registry tag).
                target = "os" if result.get("Class") == "os-pkgs" else result["Target"]
                rows.add((result.get("Type", ""), item.get("PkgPath") or target,
                          item["PkgName"], item["InstalledVersion"], item["VulnerabilityID"],
                          item["Severity"], item.get("FixedVersion") or ""))
    return sorted(rows)


def review(rows, previous, policy):
    old = {tuple(row[:5]): row[5:] for row in previous}
    blocked = False
    print(f"{len(rows)} package findings, {sum(bool(r[6]) for r in rows)} with a listed fix.")
    for row in rows:
        prior = old.get(tuple(row[:5]))
        changes = []
        if prior is None:
            changes.append("new" if policy == "changes" else "finding")
        else:
            if row[5] == "CRITICAL" and prior[0] != row[5]:
                changes.append("escalated")
            if row[6] and not prior[1]:
                changes.append("fix available")
        if changes:
            detail = " ".join(row)
            print("- " + ", ".join(changes) + " · " + re.sub(r"[^a-zA-Z0-9._:/ +@-]", "_", detail))
        if policy == "changes":
            blocked |= bool(changes)
        elif policy == "critical":
            blocked |= row[5] == "CRITICAL"
        elif policy == "fixable":
            blocked |= bool(row[6])
        elif policy == "critical-fix":
            blocked |= bool(row[6]) and row[5] == "CRITICAL"
    return blocked


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--policy", choices=("report", "changes", "critical", "fixable", "critical-fix"),
                        default="critical-fix")
    args = parser.parse_args()
    rows = classify(json.loads(args.report.read_text()))
    if args.output:
        args.output.write_text(json.dumps(rows, indent=2) + "\n")
    previous = json.loads(args.baseline.read_text()) if args.baseline else []
    if review(rows, previous, args.policy):
        sys.exit("Review the package findings before proceeding")


if __name__ == "__main__":
    main()
