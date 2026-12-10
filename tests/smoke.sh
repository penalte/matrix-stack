#!/usr/bin/env bash
set -Eeuo pipefail
trap 'echo "Smoke check failed at line $LINENO: $BASH_COMMAND" >&2' ERR

image=${1:-matrix-suite:local}
port=${MATRIX_SMOKE_PORT:-18080}
origin="http://localhost:$port"
if [[ "$port" == 8080 ]]; then
    echo "Use a public test port other than the container port 8080" >&2
    exit 1
fi
name="matrix-suite-smoke-$$"
volume="$name-data"

clean() {
    docker rm -f "$name" >/dev/null 2>&1 || true
    docker volume rm "$volume" >/dev/null 2>&1 || true
}
trap clean EXIT

docker run --rm -i --entrypoint python "$image" - < tests/check-recovery.py

start() {
    docker run -d --name "$name" --volume "$volume:/data" \
        -p "127.0.0.1:$port:8080" \
        -e MATRIX_SERVER_NAME=localhost -e "MATRIX_PUBLIC_URL=$origin" \
        -e PUID=99 -e PGID=100 \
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
[[ $(curl -fsS "$origin/") == *'<title'* ]]
[[ $(curl -fsS "$origin/.well-known/matrix/client") == *"$origin"* ]]
[[ $(curl -fsS "$origin/_matrix/client/v3/login") == *'"flows"'* ]]
[[ $(curl -fsS "$origin/_matrix/client/v1/auth_metadata") == *"$origin/auth/"* ]]
curl -fsS "$origin/livekit/jwt/healthz" >/dev/null
admin=$(curl -fsS "$origin/admin/login")
asset=$(sed -n 's/.*src="\(\/admin\/assets\/[^"]\+\.js\)".*/\1/p' <<<"$admin" | head -n 1)
[[ -n "$asset" ]]
curl -fsS "$origin$asset" >/dev/null
for page in / /admin/ /config.json; do
    headers=$(curl -fsSI "$origin$page" | tr -d '\r')
    grep -qi '^X-Frame-Options: SAMEORIGIN$' <<<"$headers"
    grep -qi '^X-Content-Type-Options: nosniff$' <<<"$headers"
    grep -qi "^Content-Security-Policy: frame-ancestors 'self'$" <<<"$headers"
done
headers=$(curl -fsSI "$origin/" | tr -d '\r')
grep -qi '^Cache-Control: no-cache$' <<<"$headers"
keys=$(curl -fsS "$origin/auth/oauth2/keys.json")
[[ "$keys" == *'"keys"'* ]]

password=$(docker exec "$name" python -c 'from secrets import token_hex; print(token_hex(24))')
docker exec "$name" mas-cli manage register-user --config /run/matrix-suite/mas.json \
    --yes --password "$password" smoke >/dev/null
login=$(printf '{"type":"m.login.password","identifier":{"type":"m.id.user","user":"smoke"},"password":"%s"}' "$password")
session=$(curl -fsS -H 'Content-Type: application/json' --data "$login" "$origin/_matrix/client/v3/login")
token=$(docker exec -i "$name" python -c 'import json, sys; print(json.load(sys.stdin)["access_token"])' <<<"$session")
docker exec -e "MATRIX_TEST_ACCESS_TOKEN=$token" -i "$name" python - < tests/check-rtc.py

for file in synapse.yaml mas.yaml livekit.yaml element-web.yaml element-admin.yaml rtc-auth.yaml \
            rtc-registration.yaml postgresql.conf
do
    [[ $(docker exec "$name" stat -c '%u:%g:%a' "/data/config/$file") == '99:100:664' ]]
done
[[ $(docker exec "$name" stat -c '%u:%g:%a' /data/config) == '99:100:2775' ]]
[[ $(docker exec "$name" stat -c '%u:%g:%a' /data/postgres) == '100:102:700' ]]
[[ $(docker exec "$name" stat -c '%u:%g:%a' /data/synapse) == '998:998:700' ]]
[[ $(docker exec "$name" stat -c '%u:%g:%a' /data/config-admin) == '0:0:700' ]]
docker exec "$name" test -f /data/config-effective/nginx-extra.conf
docker exec --user 99:100 "$name" test ! -w /data/config-effective
docker exec --user 997:997 "$name" test ! -r /run/matrix-suite/rtc-auth.json
docker exec --user 99:100 "$name" test ! -r /data/secrets/mas-encryption
mas_settings=$(docker exec "$name" cat /data/config-effective/mas.yaml)
[[ "$mas_settings" == *'[redacted database URL]'* && "$mas_settings" != *'postgresql://'* ]]
docker exec --user 99:100 -i "$name" sh -c 'cat > /data/config/element-web.yaml' <<'YAML'
default_theme: dark
YAML
docker exec "$name" sh -c 'umask 077; install -d /data/secrets/overrides/synapse; printf "%s\n" smoke-value > /data/secrets/overrides/synapse/macaroon; printf "%s\n" "macaroon_secret_key: !secret macaroon" > /data/config/synapse.yaml'

check_session() {
    local user
    user=$(curl -fsS -H "Authorization: Bearer $token" "$origin/_matrix/client/v3/account/whoami")
    [[ "$user" == *'"@smoke:localhost"'* ]]
}

check_session
docker stop -t 60 "$name" >/dev/null
docker rm "$name" >/dev/null
start
[[ $(curl -fsS "$origin/auth/oauth2/keys.json") == "$keys" ]]
[[ $(docker exec "$name" stat -c '%u:%g:%a' /data/config/element-web.yaml) == '99:100:664' ]]
web_settings=$(curl -fsS "$origin/config.json")
[[ "$web_settings" == *'"default_theme": "dark"'* && "$web_settings" == *'"m.homeserver"'* ]]
synapse_preview=$(docker exec "$name" cat /data/config-effective/synapse.yaml)
[[ "$synapse_preview" == *'[redacted file reference]'* && "$synapse_preview" != *'smoke-value'* ]]
docker exec "$name" python -c 'import json; assert json.load(open("/run/matrix-suite/synapse.json"))["macaroon_secret_key"] == "smoke-value"'
check_session
echo "Matrix Suite smoke check passed"
