#!/usr/bin/env bash
# End-to-end check of matrix-suite and matrix-rtc on one Docker host.
#
# Usage: bash tests/smoke.sh [SUITE_IMAGE] [RTC_IMAGE]
#
# Starts both images with fresh volumes on a private network, the way two hosts
# run them, and checks the public routes, sign-in, both MatrixRTC token paths,
# the RTC security boundary, an RTC outage, file permissions, and persistence
# across container replacement.
set -Eeuo pipefail
trap 'echo "Smoke check failed at line $LINENO: $BASH_COMMAND" >&2' ERR

suite_image=${1:-matrix-suite:local}
rtc_image=${2:-matrix-rtc:local}
suite_port=${MATRIX_SMOKE_PORT:-18080}
rtc_port=${MATRIX_SMOKE_RTC_PORT:-18081}
if [[ "$suite_port" == 8080 || "$rtc_port" == 8080 || "$suite_port" == "$rtc_port" ]]; then
    echo "Use two different public test ports other than the container port 8080" >&2
    exit 1
fi
suite_origin="http://localhost:$suite_port"
rtc_origin="http://localhost:$rtc_port"
run="matrix-smoke-$$"
suite="$run-suite"
suite_volume=$suite-data
rtc="$run-rtc"

clean() {
    docker rm -f "$suite" "$rtc" "$suite-preflight" >/dev/null 2>&1 || true
    docker volume rm "$suite-old" "$rtc-old" "$suite-data" "$rtc-data" "$suite-backup" "$suite-restored" "$rtc-backup" "$rtc-restored" >/dev/null 2>&1 || true
    docker network rm "$run" >/dev/null 2>&1 || true
}
trap clean EXIT

wait_healthy() {
    local container=$1 state health attempt
    for ((attempt = 0; attempt < 80; attempt++)); do
        read -r state health < <(docker inspect -f '{{.State.Status}} {{.State.Health.Status}}' "$container")
        if [[ "$health" == healthy ]]; then
            return
        fi
        if [[ "$state" != running || "$health" == unhealthy ]]; then
            break
        fi
        sleep 2
    done
    docker logs --tail 150 "$container" >&2
    echo "$container did not become healthy" >&2
    exit 1
}

start_suite() {
    docker run -d --name "$suite" --network "$run" --volume "$suite_volume:/data" --volume "$suite-backup:/backup" \
        -p "127.0.0.1:$suite_port:8080" \
        -e MATRIX_SERVER_NAME=localhost -e "MATRIX_PUBLIC_URL=$suite_origin" \
        -e "MATRIX_RTC_URL=$rtc_origin" -e "MATRIX_RTC_INTERNAL_URL=http://$rtc:8080" \
        "$@" -e MATRIX_OIDC_CLIENT_SECRET=smoke-unused -e PUID=99 -e PGID=100 "$suite_image" >/dev/null
    wait_healthy "$suite"
}

rtc_options=(
    --network "$run" --volume "$rtc-data:/data" --volume "$rtc-backup:/backup" -p "127.0.0.1:$rtc_port:8080"
    -e MATRIX_SERVER_NAME=localhost -e "MATRIX_PUBLIC_URL=$suite_origin"
    -e "MATRIX_INTERNAL_URL=http://$suite:8080" -e "MATRIX_RTC_URL=$rtc_origin"
    -e MATRIX_RTC_NODE_IP=127.0.0.1 -e MATRIX_METRICS=true -e MATRIX_BACKUP_KEEP=2 -e PUID=99 -e PGID=100
)

start_rtc() {
    docker run -d --name "$rtc" "${rtc_options[@]}" "$rtc_image" >/dev/null
    wait_healthy "$rtc"
}

# Print the HTTP status of a request: status METHOD URL [curl options...]
# The body is discarded through the pipe rather than /dev/null, which native
# Windows curl cannot open when Git Bash path conversion is off.
status() {
    local method=$1 url=$2
    shift 2
    curl -s -w '\n%{http_code}' -X "$method" "$@" "$url" | tail -n 1
}

json_field() {
    docker exec -i "$suite" python -c 'import json, sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"
}

check_session() {
    local user
    user=$(curl -fsS -H "Authorization: Bearer $token" "$suite_origin/_matrix/client/v3/account/whoami")
    [[ "$user" == *'"@smoke:localhost"'* ]]
}

check_rtc() {
    docker exec -i -e "MATRIX_TEST_ACCESS_TOKEN=$token" \
        -e "MATRIX_TEST_DELAY=${MATRIX_TEST_DELAY:-}" -e MATRIX_SUITE_INTERNAL=http://127.0.0.1:8080 -e "MATRIX_RTC_INTERNAL=http://$rtc:8080" \
        "$suite" python - < tests/check-rtc.py
}

# The direct upgrade drill reuses the same network, session and RTC checks.
if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then return 0; fi

# Each image stops supervisord once a service is FATAL, so Docker can restart it.
docker run --rm -i --entrypoint python "$suite_image" - /opt/matrix-suite/supervisord.conf < tests/check-recovery.py
docker run --rm -i --entrypoint python3 "$rtc_image" - /opt/matrix-rtc/supervisord.conf < tests/check-recovery.py

# Single sign-on takes its client secret from MATRIX_OIDC_CLIENT_SECRET or /data/secrets/oidc.
oidc_options=(
    -e MATRIX_SERVER_NAME=localhost -e "MATRIX_PUBLIC_URL=$suite_origin"
    -e MATRIX_OIDC_ISSUER=https://id.example.org -e MATRIX_OIDC_CLIENT_ID=smoke-client
)
configure_only='install -d -m 0755 /run/matrix-suite &&
    install -d -m 0700 -o matrix-synapse -g matrix-synapse /data/synapse &&
    python /opt/matrix-suite/configure.py'
if missing=$(docker run --rm "${oidc_options[@]}" --entrypoint sh "$suite_image" -c "$configure_only" 2>&1); then
    echo "matrix-suite configured single sign-on without a client secret" >&2
    exit 1
fi
[[ "$missing" == *'Set MATRIX_OIDC_CLIENT_SECRET'* ]]
docker run --rm "${oidc_options[@]}" -e MATRIX_OIDC_CLIENT_SECRET=smoke-oidc-secret \
    --entrypoint sh "$suite_image" -c "$configure_only >/dev/null 2>&1 &&
    grep -q smoke-oidc-secret /run/matrix-suite/mas.json && ! grep -rq smoke-oidc-secret /data/config-effective"

# Single sign-on creates accounts without a confirmation screen. mas.yaml can change the
# generated provider by its id and keeps its secret, and MAS accepts both configurations.
provider_check='import json, sys
config = json.load(open("/run/matrix-suite/mas.json"))
assert config["passwords"]["enabled"] is True, "OIDC must preserve local login by default"
providers = config["upstream_oauth2"]["providers"]
assert providers[0]["human_name"] == "Single sign-on"
assert len(providers) == 1 and providers[0]["client_secret"] == "smoke-oidc-secret", "provider"
imports = providers[0]["claims_imports"]
expected = "{{ user.preferred_username | lower }}" if sys.argv[1] == "skip" else "{{ user.sub }}"
assert imports["localpart"]["template"] == expected, imports
assert imports["skip_confirmation"] is (sys.argv[1] == "skip"), imports
assert imports["localpart"]["action"] == sys.argv[2] and imports["email"]["action"] == "force", imports'
mas_override='upstream_oauth2:
  providers:
    - id: 01KF5QNHKZBS6DVJN4WQMX68AG
      claims_imports:
        skip_confirmation: false
        localpart:
          action: suggest
          template: "{{ user.sub }}"'
# shellcheck disable=SC2016 # Expanded by the container's shell, from its environment.
check_mas='mas-cli config check --config /run/matrix-suite/mas.json >/dev/null && python -c "$PROVIDER_CHECK"'
docker run --rm "${oidc_options[@]}" -e MATRIX_OIDC_CLIENT_SECRET=smoke-oidc-secret -e "PROVIDER_CHECK=$provider_check" \
    --entrypoint sh "$suite_image" -c "$configure_only >/dev/null 2>&1 && $check_mas skip require"
docker run --rm "${oidc_options[@]}" -e MATRIX_OIDC_CLIENT_SECRET=smoke-oidc-secret -e "PROVIDER_CHECK=$provider_check" \
    -e "MAS_OVERRIDE=$mas_override" --entrypoint sh "$suite_image" -c \
    "install -d /data/config && printf '%s\n' \"\$MAS_OVERRIDE\" > /data/config/mas.yaml &&
    $configure_only >/dev/null 2>&1 && $check_mas confirm suggest"

# Verify the installed MAS understands the policy and the provider merge keeps its ID.
strict_check='import json
config = json.load(open("/run/matrix-suite/mas.json"))
provider, = config["upstream_oauth2"]["providers"]
assert config["account"]["reauthentication_provider"] == provider["id"]
assert provider["on_backchannel_logout"] == "logout_browser_only"'
docker run --rm "${oidc_options[@]}" -e MATRIX_OIDC_CLIENT_SECRET=smoke-oidc-secret \
    -e MATRIX_OIDC_FORCE_REAUTH=true -e MATRIX_OIDC_BACKCHANNEL_LOGOUT=logout_browser_only \
    -e "PROVIDER_CHECK=$strict_check" --entrypoint sh "$suite_image" -c "$configure_only && $check_mas"
# A custom provider label and SSO-only login are independent operator choices.
docker run --rm "${oidc_options[@]}" -e MATRIX_OIDC_CLIENT_SECRET=smoke-oidc-secret \
    -e MATRIX_OIDC_NAME="Example Login" -e MATRIX_WEB_CLIENT=sable --entrypoint sh "$suite_image" -c \
    "install -d /data/config && printf 'passwords:\n  enabled: false\n' > /data/config/mas.yaml &&
     $configure_only && mas-cli config check --config /run/matrix-suite/mas.json >/dev/null &&
     grep -q 'Example Login' /run/matrix-suite/mas.json"
if docker run --rm "${oidc_options[@]}" -e MATRIX_OIDC_CLIENT_SECRET=smoke-oidc-secret \
    -e MATRIX_OIDC_FORCE_REAUTH=invalid --entrypoint sh "$suite_image" -c "$configure_only"; then
    echo "matrix-suite accepted an invalid reauthentication policy" >&2
    exit 1
fi

# Turning off password sign-in without a provider would leave no way in.
if locked=$(docker run --rm -e MATRIX_SERVER_NAME=localhost -e "MATRIX_PUBLIC_URL=$suite_origin" \
    --entrypoint sh "$suite_image" -c \
    "install -d /data/config && printf 'passwords:\n  enabled: false\n' > /data/config/mas.yaml && $configure_only" 2>&1); then
    echo "matrix-suite turned off password sign-in without a single sign-on provider" >&2
    exit 1
fi
[[ "$locked" == *'nobody could sign in'* ]]

for image in "$suite_image" "$rtc_image"; do
    docker run --rm -i --network none --entrypoint python3 \
        -e MATRIX_SERVER_NAME=chat.example.org -e MATRIX_PUBLIC_URL=https://chat.example.org \
        -e MATRIX_RTC_URL=https://rtc.example.org "$image" - < tests/check-settings.py
done

docker network create "$run" >/dev/null
docker volume create "$suite-data" >/dev/null
docker volume create "$rtc-data" >/dev/null

# matrix-rtc refuses to start until it has the tokens that matrix-suite generates.
if missing=$(docker run --rm "${rtc_options[@]}" "$rtc_image" 2>&1); then
    echo "matrix-rtc started without the shared application-service tokens" >&2
    exit 1
fi
[[ "$missing" == *'Copy /data/secrets/rtc-as from matrix-suite'* ]]

start_suite -e MATRIX_METRICS=true -e MATRIX_ADMIN_USERNAME=firstadmin -e MATRIX_QR_LOGIN=true -e MATRIX_FEDERATION=false
[[ $(docker exec "$suite" matrixctl users list) == firstadmin ]]
[[ $(docker exec "$suite" stat -c '%u:%a' /data/secrets/initial-admin-password) == 0:600 ]]
docker exec "$suite" python -c 'import json; c=json.load(open("/run/matrix-suite/synapse.json")); assert c["experimental_features"]["msc4108_enabled"] and c["federation_domain_whitelist"] == []'
for name in rtc-as rtc-hs; do
    docker exec "$suite" cat "/data/secrets/$name" | docker run --rm -i --volume "$rtc-data:/data" \
        --entrypoint sh "$rtc_image" -c "umask 077 && cat > /data/secrets/$name"
done
start_rtc
# Scrape from the other container, keeping the normal public routes separate.
docker exec "$rtc" curl -fsS "http://$suite:9090/_synapse/metrics" | grep 'synapse_http_server_requests_received_total' >/dev/null
docker exec "$rtc" curl -fsS "http://$suite:9091/metrics" | grep 'http_server_duration_count' >/dev/null
docker exec "$suite" curl -fsS "http://$rtc:9092/metrics" | grep 'livekit_room_total' >/dev/null
[[ $(status GET "$rtc_origin/metrics") == 404 ]]
[[ $(status GET "$suite_origin/_synapse/metrics") != 200 ]]
docker exec "$suite" matrixctl templates check
docker exec "$suite" matrixctl tokens create --expires-in 300 >/dev/null 2>&1
for attempt in 1 2 3; do
    docker exec "$rtc" matrixctl backup rotate
done
docker exec "$rtc" matrixctl backup status --deep
docker exec "$rtc" matrixctl calls --wait 0
docker exec "$rtc" sh -ec '
    cd /backup/scheduled-matrix-rtc
    latest=$(cat .latest)
    mv "$latest/.scheduled" "$latest/.test-hidden"
    if matrixctl backup status --deep > /tmp/backup-result; then exit 1; fi
    grep -F "$latest" /tmp/backup-result
    grep -F "Verified alternative" /tmp/backup-result
    mv "$latest/.test-hidden" "$latest/.scheduled"
    matrixctl backup status --deep'

docker exec "$rtc" matrixctl metrics | grep -Fx 'matrix_stack_backup_valid{role="matrix-rtc"} 1'
[[ $(status GET "$suite_origin/.well-known/matrix/support") == 404 ]]
rtc_report=$(docker exec -e MATRIX_PROXY_CIDR=192.0.2.1 "$rtc" matrixctl doctor)
[[ "$rtc_report" == *"applies only to Suite"* && "$rtc_report" != *"Configured proxy trust:"* ]]
[[ $(docker exec "$rtc" sh -c 'find /backup/scheduled-matrix-rtc -name .scheduled | wc -l') == 2 ]]
for container in "$suite" "$rtc"; do
    image=$suite_image
    if [[ "$container" == "$rtc" ]]; then image=$rtc_image; fi
    docker exec "$container" matrixctl doctor
    docker exec "$container" matrixctl stats
    docker run --rm --network none --tmpfs /data --tmpfs /run -v "$container-data:/source:ro" \
        -e MATRIX_SERVER_NAME=localhost -e "MATRIX_PUBLIC_URL=$suite_origin" -e "MATRIX_RTC_URL=$rtc_origin" \
        -e MATRIX_RTC_NODE_IP=127.0.0.1 -e MATRIX_METRICS=true --entrypoint matrixctl "$image" preflight
    docker exec "$container" matrixctl backup
    docker exec "$container" matrixctl backup verify
    restore=(docker run --rm --volume "$container-backup:/backup:ro" --volume "$container-restored:/data"
             --entrypoint matrixctl "$image" restore)
    "${restore[@]}"
    if "${restore[@]}"; then exit 1; fi
done

# Exercise the host helper and template failure path against the disposable restore.
docker run -d --name "$suite-preflight" --network none -v "$suite-restored:/data" \
    -e MATRIX_SERVER_NAME=localhost -e "MATRIX_PUBLIC_URL=$suite_origin" -e "MATRIX_RTC_URL=$rtc_origin" \
    --entrypoint sleep "$suite_image" 300 >/dev/null
docker exec "$suite-preflight" sh -ec '
    cp -a /usr/local/share/mas-cli/templates /data/custom
    printf "\ntemplates: {path: /data/custom/}\n" >> /data/config/mas.yaml
'
"${PYTHON:-python3}" deploy/preflight.py "$suite-preflight" "$suite_image"
docker exec "$suite-preflight" sh -c 'printf "{{ broken" >/data/custom/pages/index.html'
if failure=$("${PYTHON:-python3}" deploy/preflight.py "$suite-preflight" "$suite_image" 2>&1); then
    echo "Preflight accepted an invalid MAS template" >&2
    exit 1
fi
[[ "$failure" == *"MAS template rendering failed"* ]]
docker exec "$suite-preflight" grep -Fxq '{{ broken' /data/custom/pages/index.html
docker rm -f "$suite-preflight" >/dev/null

# A clean start logs no supervisor or Synapse configuration warnings.
for container in "$suite" "$rtc"; do
    if docker logs "$container" 2>&1 | grep -E 'CRIT Supervisor|Config is missing|trusted key server'; then
        echo "$container logged a configuration warning at startup" >&2
        exit 1
    fi
done

# Services do not inherit the OIDC client secret variable: read supervisord's
# environment and that of each service it started.
docker exec -i "$suite" python - < tests/check-environment.py

# Homeserver routes. Calls are advertised on matrix-rtc's own origin.
[[ $(curl -fsS "$suite_origin/") == *'<title'* ]]
client=$(curl -fsS "$suite_origin/.well-known/matrix/client")
[[ "$client" == *"$suite_origin"* && "$client" == *"$rtc_origin/livekit/jwt"* ]]
[[ $(curl -fsS "$suite_origin/_matrix/client/v3/login") == *'"flows"'* ]]
[[ $(curl -fsS "$suite_origin/_matrix/client/v1/auth_metadata") == *"$suite_origin/auth/"* ]]
# Browser session queries must keep working through the proxy after the MAS 1.31.1 update.
viewer=$(curl -fsS "$suite_origin/auth/graphql" -H 'Sec-Fetch-Site: same-origin' \
    -H 'Content-Type: application/json' --data '{"query":"{ viewerSession { ... on BrowserSession { id } } }"}')
[[ $(json_field data <<<"$viewer") == *viewerSession* ]]
[[ $(status GET "$suite_origin/livekit/jwt/healthz") == 404 ]]
[[ $(curl -fsS "$suite_origin/admin/config.json") == *"\"restrictBaseUrl\": \"$suite_origin\""* ]]
[[ $(curl -fsS "$suite_origin/admin/auth-callback/") == *'/admin/assets/auth-callback/'* ]]
admin=$(curl -fsS "$suite_origin/admin/login")
asset=$(sed -n 's/.*src="\(\/admin\/assets\/[^"]\+\.js\)".*/\1/p' <<<"$admin" | head -n 1)
[[ -n "$asset" ]]
curl -fsS "$suite_origin$asset" >/dev/null
for page in / /admin/ /config.json; do
    headers=$(curl -fsSI "$suite_origin$page" | tr -d '\r')
    grep -qi '^X-Frame-Options: SAMEORIGIN$' <<<"$headers"
    grep -qi '^X-Content-Type-Options: nosniff$' <<<"$headers"
    grep -qi "^Content-Security-Policy: frame-ancestors 'self'$" <<<"$headers"
done
headers=$(curl -fsSI "$suite_origin/" | tr -d '\r')
grep -qi '^Cache-Control: no-cache$' <<<"$headers"
keys=$(curl -fsS "$suite_origin/auth/oauth2/keys.json")
[[ "$keys" == *'"keys"'* ]]

# matrix-rtc exposes signaling and token requests, and nothing else.
curl -fsS "$rtc_origin/livekit/jwt/healthz" >/dev/null
curl -fsS "$rtc_origin/livekit/sfu/" >/dev/null
[[ $(status POST "$rtc_origin/livekit/sfu/twirp/livekit.RoomService/ListRooms" \
    -H 'Content-Type: application/json' --data '{}') == 404 ]]
[[ $(status POST "$rtc_origin/sfu_webhook" --data '{}') == 404 ]]
[[ $(status GET "$rtc_origin/_matrix/client/versions") == 404 ]]

password=$(docker exec "$suite" python -c 'from secrets import token_hex; print(token_hex(24))')
docker exec "$suite" mas-cli manage register-user --config /run/matrix-suite/mas.json \
    --yes --password "$password" smoke >/dev/null
login=$(printf '{"type":"m.login.password","identifier":{"type":"m.id.user","user":"smoke"},"password":"%s"}' "$password")
token=$(curl -fsS -H 'Content-Type: application/json' --data "$login" "$suite_origin/_matrix/client/v3/login" |
    json_field access_token)
MATRIX_TEST_DELAY=1 check_rtc

# Messaging keeps working while matrix-rtc is down, and token requests fail fast.
docker stop -t 30 "$rtc" >/dev/null
docker exec "$suite" /opt/matrix-suite/healthcheck
check_session
room=$(curl -fsS -H "Authorization: Bearer $token" -H 'Content-Type: application/json' --data '{}' \
    "$suite_origin/_matrix/client/v3/createRoom" | json_field room_id)
curl -fsS -X PUT -H "Authorization: Bearer $token" -H 'Content-Type: application/json' \
    --data '{"msgtype":"m.text","body":"Calls are down, chat is not"}' \
    "$suite_origin/_matrix/client/v3/rooms/$room/send/m.room.message/smoke-outage" >/dev/null
call=$(printf '{"url":"%s/livekit/sfu","room_id":"%s","slot_id":"m.call#room","member_id":"smoke-device"}' \
    "${rtc_origin/http/ws}" "$room")
[[ $(status POST "$suite_origin/_matrix/client/v1/rtc/livekit/get_token" --max-time 40 \
    -H "Authorization: Bearer $token" -H 'Content-Type: application/json' --data "$call") == 5* ]]
docker start "$rtc" >/dev/null
wait_healthy "$rtc"

# Editable files follow PUID and PGID. Data, secrets and native overrides keep their owners.
for file in synapse.yaml mas.yaml element-web.yaml ketesa.yaml rtc-registration.yaml postgresql.conf; do
    [[ $(docker exec "$suite" stat -c '%u:%g:%a' "/data/config/$file") == '99:100:664' ]]
done
for file in livekit.yaml rtc-auth.yaml; do
    [[ $(docker exec "$rtc" stat -c '%u:%g:%a' "/data/config/$file") == '99:100:664' ]]
done
for container in "$suite" "$rtc"; do
    [[ $(docker exec "$container" stat -c '%u:%g:%a' /data/config) == '99:100:2775' ]]
    [[ $(docker exec "$container" stat -c '%u:%g:%a' /data/secrets) == '0:0:700' ]]
    [[ $(docker exec "$container" stat -c '%u:%g:%a' /data/config-admin) == '0:0:700' ]]
    docker exec "$container" test -f /data/config-effective/nginx-extra.conf
    docker exec --user 99:100 "$container" test ! -w /data/config-effective
done
[[ $(docker exec "$suite" stat -c '%u:%g:%a' /data/postgres) == '100:102:700' ]]
[[ $(docker exec "$suite" stat -c '%u:%g:%a' /data/synapse) == '998:998:700' ]]
docker exec --user 99:100 "$suite" test ! -r /data/secrets/mas-encryption
docker exec --user 997:997 "$rtc" test ! -r /run/matrix-rtc/registration.json

# Previews hide credentials.
mas_settings=$(docker exec "$suite" cat /data/config-effective/mas.yaml)
[[ "$mas_settings" == *'[redacted database URL]'* && "$mas_settings" != *'postgresql://'* ]]
as_token=$(docker exec "$suite" cat /data/secrets/rtc-as)
[[ $(docker exec "$suite" cat /data/config-effective/rtc-registration.yaml) != *"$as_token"* ]]
api_secret=$(docker exec "$rtc" cat /data/secrets/livekit-api)
[[ $(docker exec "$rtc" cat /data/config-effective/livekit.yaml) != *"$api_secret"* ]]

# Overrides, the session, signing keys and the RTC registration survive replacing the container.
docker exec --user 99:100 -i "$suite" sh -c 'cat > /data/config/element-web.yaml' <<'YAML'
default_theme: dark
YAML
docker exec "$suite" sh -c 'umask 077; install -d /data/secrets/overrides/synapse; printf "%s\n" smoke-value > /data/secrets/overrides/synapse/macaroon; printf "%s\n" "macaroon_secret_key: !secret macaroon" > /data/config/synapse.yaml'
# The operator adds branding files directly to the data directory.
docker exec --user 99:100 "$suite" sh -c 'printf "%s\n" "<svg xmlns=\"http://www.w3.org/2000/svg\"/>" > /data/branding/logo.svg && ln -s /run/matrix-suite/element.json /data/branding/linked.json'
check_session
docker exec -i "$suite" sh -c 'cat > /data/appservices/example.yaml' <<'YAML'
id: smoke-bridge
as_token: smoke-as
hs_token: smoke-hs
url: null
sender_localpart: _smoke_bridge
namespaces: {users: [], rooms: [], aliases: []}
YAML
docker exec "$suite" sh -c 'echo "support_page: https://help.example.org" > /data/config/support.yaml'
docker exec "$suite" sh -c 'echo "app_service_config_files: []" >> /data/config/synapse.yaml'
docker stop -t 60 "$suite" >/dev/null
docker rm "$suite" >/dev/null
start_suite -e MATRIX_WEB_CLIENT=sable -e MATRIX_ADMIN_USERNAME=ignoredadmin
if docker exec "$suite" curl -fsS http://127.0.0.1:9091/metrics >/dev/null 2>&1; then
    echo "MAS metrics unexpectedly enabled" >&2
    exit 1
fi
curl -fsSI "$suite_origin/.well-known/matrix/support" | grep -i 'Content-Type: application/json'
[[ $(curl -fsS "$suite_origin/.well-known/matrix/support") == *help.example.org* ]]
services=$(docker exec "$suite" matrixctl bridges list)
[[ "$services" == *smoke-bridge* && "$services" == *lk-jwt-service* ]]
[[ $(docker exec "$suite" matrixctl users list) != *ignoredadmin* ]]
docker exec "$suite" rm /data/appservices/example.yaml
[[ $(curl -fsS "$suite_origin/") == *Sable* ]]
[[ $(curl -fsS "$suite_origin/config.json") == *'"homeserverList"'* ]]
[[ $(curl -fsS "$suite_origin/login") == *Sable* ]]
[[ $(status GET "$suite_origin/.well-known/sable") == 404 ]]
[[ $(status GET "$suite_origin/livekit/jwt/healthz") == 404 ]]
[[ $(status GET "$suite_origin/_app/missing.js") == 404 ]]
[[ $(curl -fsS "$suite_origin/admin/config.json") == *restrictBaseUrl* ]]
check_session
docker stop -t 60 "$suite" >/dev/null
docker rm "$suite" >/dev/null
start_suite
[[ $(docker exec "$suite" matrixctl bridges list) != *smoke-bridge* ]]
[[ $(curl -fsS "$suite_origin/auth/oauth2/keys.json") == "$keys" ]]
[[ $(docker exec "$suite" stat -c '%u:%g:%a' /data/config/element-web.yaml) == '99:100:664' ]]
[[ $(curl -fsS "$suite_origin/admin/instance.json") == *"$suite_origin/branding/logo.svg"* ]]
web_settings=$(curl -fsS "$suite_origin/config.json")
[[ "$web_settings" == *'"default_theme": "dark"'* && "$web_settings" == *'"m.homeserver"'* ]]
[[ "$web_settings" == *'"auth_header_logo_url": "/branding/logo.svg"'* ]]
[[ $(docker exec "$suite" stat -c '%u:%g:%a' /data/branding) == '99:100:2775' ]]
logo_headers=$(curl -fsSI "$suite_origin/branding/logo.svg" | tr -d '\r')
grep -qi '^Content-Type: image/svg+xml$' <<<"$logo_headers"
grep -qi '^X-Content-Type-Options: nosniff$' <<<"$logo_headers"
[[ $(status GET "$suite_origin/branding/linked.json") != 200 ]]
synapse_preview=$(docker exec "$suite" cat /data/config-effective/synapse.yaml)
[[ "$synapse_preview" == *'[redacted file reference]'* && "$synapse_preview" != *'smoke-value'* ]]
docker exec "$suite" python -c 'import json; assert json.load(open("/run/matrix-suite/synapse.json"))["macaroon_secret_key"] == "smoke-value"'
check_session
check_rtc
echo "Matrix Suite and Matrix RTC smoke check passed"
