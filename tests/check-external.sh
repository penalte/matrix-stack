#!/usr/bin/env bash
# Interrupt setup before PostgreSQL is available, then exercise offline export.
set -Eeuo pipefail
image=${1:-matrix-suite:local}
run="matrix-db-$$"
db="$run-db"
cleanup() {
    docker rm -fv "$run" "$db" >/dev/null 2>&1 || true
    docker volume rm "$run-data" "$run-backup" >/dev/null 2>&1 || true
    docker network rm "$run" >/dev/null 2>&1 || true
}
trap cleanup EXIT
docker network create --internal "$run" >/dev/null
options=(--network "$run" -e MATRIX_SERVER_NAME=localhost -e MATRIX_PUBLIC_URL=http://localhost:18080
         -e "MATRIX_DB_HOST=$db" -e MATRIX_DB_SSLMODE=disable)
docker run --rm --network none -v "$run-data:/data" --entrypoint sh "$image" -ec '
    umask 077
    mkdir /data/secrets
    for role in synapse mas; do echo "$role-fixture" >"/data/secrets/$role-db"; done'
if docker run --rm "${options[@]}" -v "$run-data:/data" "$image" >/dev/null 2>&1; then
    echo "Missing database unexpectedly accepted" >&2
    exit 1
fi
docker run --rm -v "$run-data:/data:ro" --network none --entrypoint sh "$image" -ec '
    test -s /data/.suite-bootstrap && test ! -e /data/.suite-initialized'
create_cluster() {
docker run -d --name "$db" --network "$run" -e POSTGRES_PASSWORD=fixture \
    postgres:17-trixie@sha256:00bac32e99d4924150fa2a55aa5ae7ef0cea493b04f9484af55219ca20152a57 >/dev/null
for _ in {1..60}; do
    if docker exec "$db" pg_isready -h 127.0.0.1 -U postgres >/dev/null; then break; fi
    sleep 1
done
for role in synapse mas; do
    docker exec "$db" psql -v ON_ERROR_STOP=1 -U postgres \
        -c "CREATE ROLE $role LOGIN PASSWORD '$role-fixture'" \
        -c "CREATE DATABASE $role OWNER $role TEMPLATE template0 ENCODING 'UTF8' LOCALE 'C'"
done
for role in synapse mas; do
    docker exec "$db" psql -U postgres -d "$role" -c "GRANT EXECUTE ON FUNCTION pg_control_system() TO $role"
done
}
create_cluster
id=$(docker exec "$db" psql -AtU postgres -c 'SELECT system_identifier FROM pg_control_system()')
options+=(-e "MATRIX_DB_SYSTEM_ID=$id")
docker run -d --name "$run" "${options[@]}" -v "$run-data:/data" "$image" >/dev/null
for _ in {1..75}; do
    if [[ $(docker inspect -f '{{.State.Health.Status}}' "$run") == healthy ]]; then break; fi
    if [[ $(docker inspect -f '{{.State.Status}}' "$run") != running ]]; then docker logs "$run"; exit 1; fi
    sleep 2
done
docker exec "$run" matrixctl status
export_args=(--rm "${options[@]}" -v "$run-data:/data:ro" -v "$run-backup:/backup" --entrypoint matrixctl)
if docker run "${export_args[@]}" "$image" migrate offline; then
    echo "Live external databases should be refused" >&2
    exit 1
fi
docker stop -t 60 "$run" >/dev/null
docker run "${export_args[@]}" "$image" migrate offline
docker run --rm --network none -v "$run-data:/data" --entrypoint sh "$image" -ec '
    test ! -e /data/.suite-bootstrap
    test -s /data/.database-oids
    echo changed > /data/.database-oids'
if docker run "${export_args[@]}" "$image" migrate offline; then exit 1; fi
docker rm -fv "$db" >/dev/null
create_cluster
if result=$(docker run --rm "${options[@]}" -v "$run-data:/data:ro" --entrypoint python "$image" \
    -c 'import sys; sys.path.insert(0,"/opt/matrix-suite"); import database; database.check_oids()' 2>&1); then exit 1; fi
[[ "$result" == *"system identifier changed"* ]]
echo 'External setup retry, idle export and database replacement checks passed'
