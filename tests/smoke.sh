#!/usr/bin/env bash
set -euo pipefail

image=${1:-matrix-suite:local}
port=${MATRIX_SMOKE_PORT:-18080}
origin="http://localhost:$port"
name="matrix-suite-smoke-$$"
volume="$name-data"

clean() {
    docker rm -f "$name" >/dev/null 2>&1 || true
    docker volume rm "$volume" >/dev/null 2>&1 || true
}
trap clean EXIT

start() {
    docker run -d --name "$name" --volume "$volume:/data" \
        -p "127.0.0.1:$port:8080" \
        -e MATRIX_SERVER_NAME=localhost -e "MATRIX_PUBLIC_URL=$origin" \
        -e MATRIX_RTC_NODE_IP=127.0.0.1 "$image" >/dev/null

    for ((attempt=0; attempt<80; attempt++)); do
        read -r state health < <(docker inspect -f '{{.State.Status}} {{.State.Health.Status}}' "$name")
        if [[ "$health" == healthy ]]; then
            return
        fi
        if [[ "$state" != running || "$health" == unhealthy ]]; then
            break
        fi
        sleep 2
    done
    docker logs --tail 150 "$name" >&2
    echo "The Matrix container did not become healthy" >&2
    exit 1
}

docker volume create "$volume" >/dev/null
start
curl -fsS "$origin/" | grep -q '<title'
curl -fsS "$origin/.well-known/matrix/client" | grep -F "$origin"
curl -fsS "$origin/_matrix/client/v3/login" | grep -q '"flows"'
curl -fsS "$origin/_matrix/client/v1/auth_metadata" | grep -F "$origin/auth/"
curl -fsS "$origin/livekit/jwt/healthz" >/dev/null
admin=$(curl -fsS "$origin/admin/login")
asset=$(sed -n 's/.*src="\(\/admin\/assets\/[^"]\+\.js\)".*/\1/p' <<<"$admin" | head -n 1)
[[ -n "$asset" ]]
curl -fsS "$origin$asset" -o /dev/null
keys=$(curl -fsS "$origin/auth/oauth2/keys.json")
[[ "$keys" == *'"keys"'* ]]

docker stop -t 60 "$name" >/dev/null
docker rm "$name" >/dev/null
start
[[ $(curl -fsS "$origin/auth/oauth2/keys.json") == "$keys" ]]
echo "Matrix Suite smoke check passed"
