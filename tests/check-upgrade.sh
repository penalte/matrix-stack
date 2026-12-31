#!/usr/bin/env bash
# Cold recovery and direct upgrade from the two immutable AMD64 releases.
set -Eeuo pipefail
# shellcheck source=tests/smoke.sh
source tests/smoke.sh
candidate_suite=$suite_image
candidate_rtc=$rtc_image
suite_image=ghcr.io/penalte/matrix-suite@sha256:4b7c3b458758129c821b8e9a0e7e800779b65118765701a2e38d43578d40add0
rtc_image=ghcr.io/penalte/matrix-rtc@sha256:23128e4536c5ef7ee64758b4a91496bc54353fcc82552ac575aa763efdf73d2a
docker network create "$run" >/dev/null
start_suite -e MATRIX_WEB_CLIENT=sable
for name in rtc-as rtc-hs; do
    docker exec "$suite" cat "/data/secrets/$name" | docker run --rm -i -v "$rtc-data:/data" \
        --entrypoint sh "$rtc_image" -c "umask 077; mkdir -p /data/secrets; cat > /data/secrets/$name"
done
start_rtc
keys=$(curl -fsS "$suite_origin/auth/oauth2/keys.json")
password=$(docker exec "$suite" python -c 'from secrets import token_hex; print(token_hex(24))')
docker exec "$suite" mas-cli manage register-user --config /run/matrix-suite/mas.json \
    --yes --password "$password" smoke >/dev/null
login=$(printf '{"type":"m.login.password","identifier":{"type":"m.id.user","user":"smoke"},"password":"%s"}' "$password")
token=$(curl -fsS -H 'Content-Type: application/json' --data "$login" "$suite_origin/_matrix/client/v3/login" |
    json_field access_token)
check_rtc

docker exec "$suite" sh -ec '
    cp -a /usr/local/share/mas-cli/templates /data/custom
    echo "<!-- test footer -->" >> /data/custom/pages/index.html
    echo "<!-- PENALTE fixture -->" >> /data/custom/components/idp_brand.html
    echo "templates: {path: /data/custom}" > /data/config/mas.yaml
    echo "default_theme: dark" > /data/config/element-web.yaml
    echo "# operator configuration" >> /data/config/sable.yaml
    echo "location = /test-brand { return 200 ok; }" > /data/config-admin/nginx-extra.conf
    echo "<svg/>" >/data/branding/logo.svg
'
hashes() {
    docker exec "$suite" sh -c 'sha256sum /data/config/mas.yaml /data/config/sable.yaml /data/config/element-web.yaml /data/custom/pages/index.html /data/custom/components/idp_brand.html /data/config-admin/nginx-extra.conf /data/branding/logo.svg /data/synapse/signing.key /data/secrets/rtc-*'
}
initial=$(hashes)
docker stop -t 60 "$rtc" "$suite" >/dev/null
docker rm "$rtc" "$suite" >/dev/null
for role in matrix-suite matrix-rtc; do
    name=$suite
    image=$candidate_suite
    if [[ $role == matrix-rtc ]]; then name=$rtc; image=$candidate_rtc; fi
    docker run --rm --network none -v "$name-data:/source:ro" -v "$name-backup:/legacy" \
        --entrypoint sh "$image" -ec 'cd /legacy; tar -C /source -cf data.tar .; sha256sum data.tar >SHA256SUMS'
    docker run --rm -i --network none -v "$name-backup:/legacy:ro" -v "$name-old:/data" \
        --entrypoint python3 "$image" - "$role" < deploy/stage-legacy.py
done
# Exercise the old images against staged data before trying the new ones.
# shellcheck disable=SC2034 # consumed by start_suite in smoke.sh
suite_volume=$suite-old
rtc_options=("${rtc_options[@]/"$rtc-data:"/"$rtc-old:"}")
start_rtc
start_suite -e MATRIX_WEB_CLIENT=sable
check_session
check_rtc
docker stop -t 60 "$rtc" "$suite" >/dev/null
docker rm "$rtc" "$suite" >/dev/null
suite_image=$candidate_suite
rtc_image=$candidate_rtc
start_rtc
start_suite -e MATRIX_WEB_CLIENT=sable
check_session
check_rtc
[[ $(hashes) == "$initial" ]]
[[ $(curl -fsS "$suite_origin/auth/oauth2/keys.json") == "$keys" ]]
[[ $(curl -fsS "$suite_origin/test-brand") == ok ]]
[[ $(curl -fsS "$suite_origin/") == *Sable* ]]
[[ $(curl -fsS "$suite_origin/admin/config.json") == *restrictBaseUrl* ]]
docker exec "$suite" matrixctl templates check
echo "Cold recovery and direct 0.2.8 upgrade passed"
