#!/usr/bin/env bash
# Standalone Synapse fixture. No network, published ports or real user data.
set -Eeuo pipefail
image=${1:-matrix-suite:local}
name="mas-drill-$$"
cleanup() {
    docker rm -fv "$name" >/dev/null 2>&1 || true
    docker volume rm "$name-source" "$name-dry" "$name-real" >/dev/null 2>&1 || true
}
trap cleanup EXIT
docker run --rm --network none -i -v "$name-source:/legacy" --entrypoint bash "$image" -se <<'FIXTURE'
set -eu
cd /legacy
pg=/usr/lib/postgresql/17/bin
install -d -o postgres -g postgres /tmp/pg /run/postgresql
runuser -u postgres -- "$pg/initdb" -D /tmp/pg --locale=C --encoding=UTF8 >/dev/null
runuser -u postgres -- "$pg/pg_ctl" -D /tmp/pg -l /tmp/pg/server.log -w start
createdb -U postgres synapse
cat >homeserver.yaml <<'YAML'
server_name: localhost
public_baseurl: http://localhost:8008/
report_stats: false
signing_key_path: /legacy/signing.key
macaroon_secret_key: disposable-fixture-macaroon
registration_shared_secret: disposable-registration
media_store_path: /legacy/media
listeners:
  - port: 8008
    type: http
    bind_addresses: [127.0.0.1]
    resources: [{names: [client, federation]}]
database:
  name: psycopg2
  args: {user: postgres, database: synapse, host: 127.0.0.1}
YAML
mkdir -p media
echo sample > media/fixture.txt
python -m synapse.app.homeserver -c homeserver.yaml --generate-keys
python -m synapse.app.homeserver -c homeserver.yaml >/tmp/synapse.log 2>&1 &
server=$!
for _ in {1..90}; do
    if curl -fsS http://127.0.0.1:8008/health >/dev/null 2>&1; then break; fi
    kill -0 "$server" || { tail -30 /tmp/synapse.log; exit 1; }
    sleep 1
done
register_new_matrix_user -c homeserver.yaml -u original -p temporary-fixture-password --no-admin http://127.0.0.1:8008
kill -TERM "$server"
wait "$server" || true
pg_dump -U postgres -Fc --no-owner --no-privileges synapse >synapse.dump
runuser -u postgres -- "$pg/pg_ctl" -D /tmp/pg -m fast -w stop
FIXTURE
options=(--network none -e MATRIX_SERVER_NAME=localhost -e MATRIX_PUBLIC_URL=http://localhost:18080)
for mode in dry real; do
    args=()
    if [[ $mode == dry ]]; then args=(--dry-run); fi
    docker run --rm "${options[@]}" -v "$name-source:/legacy:ro" -v "$name-$mode:/data" \
        --entrypoint matrixctl "$image" migrate synapse "${args[@]}"
done
docker run --rm --network none -v "$name-dry:/data:ro" --entrypoint sh "$image" -ec \
    'test -f /data/.import-pending && test ! -f /data/.suite-initialized'
docker run -d --name "$name" "${options[@]}" -v "$name-real:/data" "$image" >/dev/null
for _ in {1..80}; do
    if [[ $(docker inspect -f '{{.State.Health.Status}}' "$name") == healthy ]]; then break; fi
    sleep 2
done
docker exec "$name" matrixctl status
docker exec "$name" grep -qx sample /data/synapse/media/fixture.txt
docker exec "$name" curl -fsS -H 'Content-Type: application/json' \
    --data '{"type":"m.login.password","identifier":{"type":"m.id.user","user":"original"},"password":"temporary-fixture-password"}' \
    http://127.0.0.1:8080/_matrix/client/v3/login | grep '"access_token"' >/dev/null
echo "Native dry run and original password login passed"
