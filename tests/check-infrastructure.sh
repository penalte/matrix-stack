#!/usr/bin/env bash
# Full portable recovery drill in disposable volumes, without a remote account.
set -euo pipefail
image=${1:-matrix-suite:local}
name="matrix-recovery-$$"
cleanup() {
    docker rm -f "$name" >/dev/null 2>&1 || true
    docker volume rm "$name-data" "$name-config" "$name-export" "$name-repo" "$name-fetched" "$name-import" >/dev/null 2>&1 || true
}
trap cleanup EXIT

start() {
    docker run -d --name "$name" --network none -v "$1:/data" -v "$name-export:/backup" \
        -e MATRIX_SERVER_NAME=localhost -e MATRIX_PUBLIC_URL=http://localhost:18080 \
        -e "MATRIX_ADMIN_USERNAME=$2" "$image" >/dev/null
    for _ in {1..80}; do
        if [[ $(docker inspect -f '{{.State.Health.Status}}' "$name") == healthy ]]; then
            return
        fi
        sleep 2
    done
    docker logs --tail 20 "$name"
    exit 1
}
start "$name-data" original
docker exec "$name" matrixctl migrate export
docker stop -t 60 "$name" >/dev/null
docker rm "$name" >/dev/null
docker run --rm --network none -v "$name-config:/offsite" --entrypoint sh "$image" -ec '
    umask 077
    echo /repository >/offsite/repository
    openssl rand -hex 32 >/offsite/password
'
offsite() {
    docker run --rm --network none -v "$name-config:/offsite:ro" -v "$name-repo:/repository" \
        -v "$1:/backup" --entrypoint matrixctl "$image" offsite "${@:2}"
}
offsite "$name-export" init
offsite "$name-export" push
offsite "$name-export" check
id=$(offsite "$name-export" list | awk 'length($1)==8 && $1 ~ /^[0-9a-f]+$/ {print $1}')
[[ "$id" =~ ^[0-9a-f]{8}$ ]]
offsite "$name-fetched" fetch "$id"
docker run --rm --network none -v "$name-fetched:/backup:ro" -v "$name-import:/data" \
    -e MATRIX_SERVER_NAME=localhost --entrypoint matrixctl "$image" migrate import
start "$name-import" ignored
[[ $(docker exec "$name" matrixctl users list) == original ]]
echo "Encrypted portable recovery passed"
