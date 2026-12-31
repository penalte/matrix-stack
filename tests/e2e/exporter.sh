#!/usr/bin/env bash
# Scrape the private PostgreSQL sidecar with exactly the documented grants.
set -euo pipefail
lab=matrix-pg-exporter-$$
work=$(mktemp -d)
host_dir=$(cd "$work" && (pwd -W 2>/dev/null || pwd))
export MATRIX_EXPORTER_PASSWORD_FILE="$host_dir/password"
compose() {
    docker compose -p "$lab" -f "$host_dir/compose.yaml" "$@"
}
cleanup() {
    compose down >/dev/null 2>&1 || true
    docker rm -fv "$lab" >/dev/null 2>&1 || true
    docker volume rm "$lab-data" >/dev/null 2>&1 || true
    rm -f "$work/postgres-exporter.yml" "$work/exporter-user" "$work/password" "$work/compose.yaml" "$work/metrics"
    rmdir "$work"
}
trap cleanup EXIT
cp deploy/monitoring/{exporter-user,postgres-exporter.yml} "$work/"
sed "s/container:matrix-suite/container:$lab/" deploy/monitoring/compose.postgres.yaml > "$work/compose.yaml"
grep -q "network_mode: container:$lab$" "$work/compose.yaml"
docker run -d --name "$lab" --network none -v "$lab-data:/data" \
    -e MATRIX_SERVER_NAME=localhost -e MATRIX_PUBLIC_URL=http://localhost:18080 matrix-suite:ci >/dev/null
for _ in {1..70}; do
    if [[ $(docker inspect -f '{{.State.Health.Status}}' "$lab") == healthy ]]; then break; fi
    sleep 2
done
docker exec -i "$lab" runuser -u postgres -- psql -v ON_ERROR_STOP=1 <deploy/monitoring/postgres-exporter.sql
docker exec "$lab" openssl rand -hex 32 >"$work/password"
# Non-root sidecar reads a disposable secret, protected by the private parent directory.
chmod 644 "$work/password"
cat "$work/password" "$work/password" | docker exec -i "$lab" runuser -u postgres -- psql \
    -v ON_ERROR_STOP=1 -c '\password matrix_exporter'
compose up -d
docker exec "$lab" curl -fsS --retry 5 --retry-connrefused --retry-delay 1 \
    http://127.0.0.1:9187/metrics >"$work/metrics"
grep -Fx 'pg_up 1' "$work/metrics"
grep -Fx 'pg_exporter_last_scrape_error 0' "$work/metrics"
for db in synapse mas; do
    grep -E "^pg_stat_database_numbackends\\{.*datname=\"$db\"" "$work/metrics"
done
if compose logs | grep -E 'level=(WARN|ERROR)'; then exit 1; fi
echo 'PostgreSQL exporter collected both databases on private loopback'
