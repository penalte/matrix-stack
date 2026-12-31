#!/usr/bin/env bash
# Disposable HTTPS hosts, with only loopback published ports.
set -euo pipefail
image=matrix-suite:ci
lab=matrix-browser-$$
cleanup() {
    docker rm -fv "$lab" "$lab-id" >/dev/null 2>&1 || true
    docker volume rm "$lab-data" "$lab-tls" >/dev/null 2>&1 || true
    docker network rm "$lab" >/dev/null 2>&1 || true
}
trap cleanup EXIT
docker network create "$lab" >/dev/null
docker run --rm --network none -v "$lab-data:/data" -v "$lab-tls:/lab" --entrypoint sh "$image" -ec '
    mkdir -p /data/config-admin /data/config
    cp -a /usr/local/share/mas-cli/templates /data/custom
    echo "<!-- test-brand -->" >> /data/custom/pages/index.html
    echo "<!-- test-idp -->" >> /data/custom/components/idp_brand.html
    openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=LabCA -keyout /tmp/ca.key -out /lab/ca 2>/dev/null
    openssl req -new -newkey rsa:2048 -nodes -subj /CN=chat.example.org -keyout /lab/key -out /tmp/server.csr 2>/dev/null
    echo "subjectAltName=DNS:chat.example.org,DNS:id.example.org" > /tmp/leaf
    openssl x509 -req -in /tmp/server.csr -days 1 -CA /lab/ca -CAkey /tmp/ca.key -CAcreateserial -extfile /tmp/leaf -out /lab/cert
    printf "listen 18443 ssl;\nssl_certificate /lab/cert;\nssl_certificate_key /lab/key;\n" > /data/config-admin/nginx-extra.conf
    printf "templates: {path: /data/custom}\naccount:\n  password_registration_enabled: true\n  password_registration_email_required: false\n  password_registration_token_required: true\n" >/data/config/mas.yaml
    echo "support_page: https://chat.example.org:18443/help" >/data/config/support.yaml
'
docker create --name "$lab-id" --no-healthcheck --network "$lab" --network-alias id.example.org -p 127.0.0.1:18444:18444 \
    -v "$lab-tls:/lab:ro" --entrypoint python "$image" /tmp/provider.py >/dev/null
docker cp tests/e2e/provider.py "$lab-id:/tmp/provider.py"
docker start "$lab-id" >/dev/null
start() {
    docker run -d --name "$lab" --network "$lab" --network-alias chat.example.org -p 127.0.0.1:18443:18443 \
        -v "$lab-data:/data" -v "$lab-tls:/lab:ro" -e SSL_CERT_FILE=/lab/ca \
        -e MATRIX_PUBLIC_URL=https://chat.example.org:18443 -e MATRIX_SERVER_NAME=chat.example.org \
        -e MATRIX_STARTUP_SUMMARY=true -e MATRIX_ADMIN_USERNAME=operator \
        -e MATRIX_ELEMENT_ADMIN_PROFILE=locked -e MATRIX_QR_LOGIN=true "$@" "$image" >/dev/null
    for _ in {1..100}; do
        if [[ $(docker inspect -f '{{.State.Health.Status}}' "$lab") == healthy ]]; then return; fi
        if [[ $(docker inspect -f '{{.State.Running}}' "$lab") != true ]]; then break; fi
        sleep 2
    done
    docker logs --tail 20 "$lab"
    exit 1
}
for mode in element admin sable disabled; do
    case "$mode" in
      element) start ;;
      admin) start -e MATRIX_ADMIN_UI=element ;;
      sable) start -e MATRIX_WEB_CLIENT=sable -e MATRIX_ADMIN_UI=element \
          -e MATRIX_OIDC_ISSUER=https://id.example.org:18444 -e MATRIX_OIDC_CLIENT_ID=lab \
          -e MATRIX_OIDC_CLIENT_SECRET=fixture -e MATRIX_OIDC_FORCE_REAUTH=true \
          -e MATRIX_OIDC_BACKCHANNEL_LOGOUT=logout_browser_only ;;
      disabled) start -e MATRIX_ADMIN_UI=none ;;
    esac
    node tests/e2e/browser.cjs "$lab" "$mode"
    docker stop -t 60 "$lab" >/dev/null
    docker rm "$lab" >/dev/null
done
