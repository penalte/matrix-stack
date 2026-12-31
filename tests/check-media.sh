#!/usr/bin/env bash
# Real Synapse requests to an isolated S3 API emulator over TLS.
set -euo pipefail
image=matrix-suite:ci
lab=matrix-media-$$
cleanup() {
    docker rm -fv "$lab" "$lab-s3" >/dev/null 2>&1 || true
    docker volume rm "$lab-data" "$lab-new" "$lab-backup" "$lab-tls" >/dev/null 2>&1 || true
    docker network rm "$lab" >/dev/null 2>&1 || true
}
trap cleanup EXIT
docker network create --internal "$lab" >/dev/null
docker run --rm --network none -v "$lab-tls:/tls" -v "$lab-data:/data" --entrypoint sh "$image" -ec '
    mkdir -m700 /data/secrets
    echo fixture >/data/secrets/s3-access-key
    echo private >/data/secrets/s3-secret-key
    openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=bucket.example.org \
        -addext "subjectAltName=DNS:bucket.example.org" -keyout /tls/key -out /tls/cert 2>/dev/null
    chmod 644 /tls/key'
docker run -d --name "$lab-s3" --network "$lab" --network-alias bucket.example.org -v "$lab-tls:/tls:ro" \
    -e S3_IGNORE_SUBDOMAIN_BUCKETNAME=true --entrypoint moto_server motoserver/moto@sha256:9d6a02f85c40484818cece7a5f54cb27ca4a5eabcfe395c8da1462dcd4997219 \
    -H 0.0.0.0 -p 5000 -c /tls/cert -k /tls/key >/dev/null
start() {
    docker run -d --name "$lab" --network "$lab" -v "$lab-$1:/data" -v "$lab-backup:/backup" -v "$lab-tls:/tls:ro" \
        -e MATRIX_PUBLIC_URL=http://localhost:18080 -e MATRIX_SERVER_NAME=localhost -e MATRIX_ADMIN_USERNAME=tester \
        -e MATRIX_S3_ENDPOINT=https://bucket.example.org:5000 -e AWS_CA_BUNDLE=/tls/cert \
        -e MATRIX_S3_BUCKET="$2" "$image" >/dev/null
    for _ in {1..100}; do
        if [[ $(docker inspect -f '{{.State.Health.Status}}' "$lab") == healthy ]]; then return; fi
        sleep 2
    done
    exit 1
}
start data lab-source
docker exec -i "$lab" python - < tests/e2e/media.py
docker exec "$lab" matrixctl migrate export
docker stop -t 60 "$lab" >/dev/null
docker rm "$lab" >/dev/null
docker run --rm --network none -v "$lab-backup:/backup:ro" -v "$lab-new:/data" -e MATRIX_SERVER_NAME=localhost \
    --entrypoint matrixctl "$image" migrate import
start new lab-target
docker exec -i "$lab" python - restored < tests/e2e/media.py
