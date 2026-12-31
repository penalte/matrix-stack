#!/usr/bin/env bash
set -euo pipefail
failed=0
for role in matrix-suite matrix-rtc; do
  echo "## $role" >> "$GITHUB_STEP_SUMMARY"
  args=()
  if [[ -f "baseline/$role.findings.json" ]]; then args=(--baseline "baseline/$role.findings.json"); fi
  python3 .github/security_review.py "${args[@]}" "reports/$role.json" --policy "$POLICY" \
    --output "reports/$role.findings.json" >> "$GITHUB_STEP_SUMMARY" || failed=1
done
exit "$failed"
