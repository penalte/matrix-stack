#!/usr/bin/env bash
# Run from the Docker host with a private node_exporter textfile directory.
set -euo pipefail
role=${1:?matrix-suite or matrix-rtc}
directory=${2:?textfile collector directory}
[[ "$role" == matrix-suite || "$role" == matrix-rtc ]]
shift 2
tmp=$(mktemp "$directory/.$role.XXXXXX")
trap 'rm -f -- "$tmp"' EXIT
docker exec "$role" matrixctl metrics "$@" > "$tmp"
grep -q '^matrix_stack_collection_timestamp_seconds' "$tmp"
chmod 0644 "$tmp"
mv -f -- "$tmp" "$directory/$role.prom"
