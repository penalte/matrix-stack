#!/usr/bin/env bash
# Run from the repository root after npm ci --prefix tests/e2e.
set -euo pipefail
set -- matrix-suite:ci matrix-rtc:ci
# shellcheck source=tests/smoke.sh
source tests/smoke.sh
trap 'docker rm -fv "$run-browser" >/dev/null 2>&1 || true; clean' EXIT
docker network create "$run" >/dev/null
rtc_origin=https://rtc.example.org
start_suite
password=$(docker exec "$suite" openssl rand -hex 24)
for user in caller receiver; do
    docker exec "$suite" mas-cli manage register-user --config /run/matrix-suite/mas.json \
        --yes --password "$password" "$user" >/dev/null
done
docker exec "$suite" tar -C /data/secrets -cf - rtc-as rtc-hs |
    docker run --rm -i -v "$rtc-data:/data" --entrypoint sh "$rtc_image" -ec '
        mkdir -m700 /data/secrets
        tar -C /data/secrets -xf -
        openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=rtc.example.org \
            -addext "subjectAltName=DNS:rtc.example.org" -keyout /data/secrets/turn.key \
            -out /data/secrets/turn.crt 2>/dev/null'
docker run -d --name "$rtc" "${rtc_options[@]}" -e "MATRIX_RTC_URL=$rtc_origin" -e MATRIX_EMBEDDED_TURN=both \
    --entrypoint sh "$rtc_image" -ec 'MATRIX_RTC_NODE_IP=$(hostname -i); export MATRIX_RTC_NODE_IP
        mkdir -p /data/config
        printf "turn:\n  allow_restricted_peer_cidrs: [%s/32]\n" "$MATRIX_RTC_NODE_IP" >/data/config/livekit.yaml
        exec /opt/matrix-rtc/entrypoint' >/dev/null
wait_healthy "$rtc"
node_ip=$(docker exec "$rtc" hostname -i)
docker exec "$rtc" cat /data/secrets/turn.crt | docker exec -i "$suite" python -c '
import socket, ssl, sys
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
ctx.load_verify_locations(cadata=sys.stdin.read())
with socket.create_connection((sys.argv[1],5349),timeout=10) as sock:
    with ctx.wrap_socket(sock,server_hostname="rtc.example.org") as tls:
        print("TURN TLS",tls.version())' "$node_ip"
browser=mcr.microsoft.com/playwright:v1.66.1-noble@sha256:6e51ecafc37cbc4a35e851b5610767561f89e7f0de7d2e91032b74a24f854199
docker create -v "$(pwd -W 2>/dev/null || pwd)/tests/e2e:/lab:ro" --name "$run-browser" --network "$run" --shm-size=512m -e "TEST_PASSWORD=$password" \
    "$browser" node /lab/calls.cjs "http://$suite:8080" "${rtc_origin/http/ws}/livekit/sfu" "$node_ip" >/dev/null
docker start "$run-browser" >/dev/null
busy=false
for _ in {1..120}; do
    [[ $(docker inspect -f '{{.State.Running}}' "$run-browser") == true ]] || break
    if [[ $(docker exec "$rtc" matrixctl calls) == *"participants: 2 busy"* ]]; then busy=true; fi
    sleep 1
done
docker logs "$run-browser"
[[ $(docker inspect -f '{{.State.Running}}' "$run-browser") == false ]]
[[ $busy == true && $(docker wait "$run-browser") == 0 ]] || exit 1
docker exec "$rtc" matrixctl calls --wait 30
