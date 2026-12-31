#!/usr/bin/env bash
# Scan only local candidate images. The scanner never receives the Docker socket.
set -euo pipefail
scanner=aquasec/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36
mkdir -p reports
for image in matrix-suite matrix-rtc; do
    docker save "$image:ci" -o "$RUNNER_TEMP/candidate.tar"
    scan=(docker run --rm -v "$RUNNER_TEMP/candidate.tar:/image.tar:ro" -v trivy-cache:/root/.cache/trivy
          "$scanner" image --input /image.tar --scanners vuln --no-progress --timeout 12m)
    "${scan[@]}" --format cyclonedx > "reports/$image.cdx.json"
    "${scan[@]}" --severity HIGH,CRITICAL --format table > "reports/$image.trivy.txt"
    "${scan[@]}" --severity HIGH,CRITICAL --format json > "reports/$image.json"
    if [[ "${SARIF:-false}" == true ]]; then
        "${scan[@]}" --severity HIGH,CRITICAL --format sarif > "reports/$image.sarif"
    fi
    cat "reports/$image.trivy.txt"
    rm "$RUNNER_TEMP/candidate.tar"
done
