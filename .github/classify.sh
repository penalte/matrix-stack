#!/usr/bin/env bash
set -euo pipefail
failed=0
for role in matrix-suite matrix-rtc; do
  echo "## $role" >> "$GITHUB_STEP_SUMMARY"
  python3 .github/security_review.py "reports/$role.json" --policy "$POLICY" \
    --output "reports/$role.findings.json" >> "$GITHUB_STEP_SUMMARY" || failed=1
done
exit "$failed"
