#!/usr/bin/env bash
# Identical AMD64 validation for release and dependency candidates.
set -euo pipefail
suite=${1:-matrix-suite:ci}
rtc=${2:-matrix-rtc:ci}
bash tests/smoke.sh "$suite" "$rtc"
docker run --rm --network none -i --entrypoint python3 "$rtc" - < tests/check-scheduling.py
bash tests/check-backup.sh "$suite"
bash tests/check-upgrade.sh "$suite" "$rtc"
bash tests/check-external.sh "$suite"
bash tests/check-infrastructure.sh "$suite"
bash tests/check-syn2mas.sh "$suite"
