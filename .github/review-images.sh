#!/usr/bin/env bash
# Pull released images directly, including versions which predate SBOMs.
set -euo pipefail
scanner=$(sed -n 's/^scanner=//p' .github/scan.sh)
[[ "$scanner" =~ ^aquasec/trivy:.*@sha256:[a-f0-9]{64}$ ]]
latest=$(gh release view --json tagName --jq .tagName)
read -ra deployed <<< "${DEPLOYED:-}"
(( ${#deployed[@]} <= 5 )) || exit 1
if (( ${#deployed[@]} == 0 )); then
    echo "::warning::Latest release only. Set MATRIX_DEPLOYED_VERSIONS to cover older deployments."
    echo "No deployed versions supplied. Only the latest release is monitored." >> "$GITHUB_STEP_SUMMARY"
fi
failed=0
mkdir -p reports
for version in "${latest#v}" "${deployed[@]}"; do
    [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
    folder="reports/$version"
    [[ ! -d "$folder" ]] || continue
    mkdir "$folder"
    assets=$(gh release view "v$version" --json assets --jq '.assets[].name')
    for role in matrix-suite matrix-rtc; do
        image="ghcr.io/${GITHUB_REPOSITORY_OWNER,,}/$role:$version"
        echo "## $image" >> "$GITHUB_STEP_SUMMARY"
        docker run --rm -v trivy-cache:/root/.cache/trivy "$scanner" image --image-src remote \
            --scanners vuln --severity HIGH,CRITICAL --format json --no-progress --timeout 12m \
            "$image" > "$folder/$role.json"
        if grep -Fxq "$role.findings.json" <<< "$assets"; then
            gh release download "v$version" -p "$role.findings.json" -D "$folder"
            python3 .github/security_review.py "$folder/$role.json" --policy changes \
                --baseline "$folder/$role.findings.json" >> "$GITHUB_STEP_SUMMARY" || failed=1
        else
            echo "No package baseline for this release. Applying $POLICY policy." >> "$GITHUB_STEP_SUMMARY"
        fi
        python3 .github/security_review.py "$folder/$role.json" --policy "$POLICY" \
            --output "$folder/$role.current.json" >> "$GITHUB_STEP_SUMMARY" || failed=1
    done
done
exit "$failed"
