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
if [[ -n "${PORTABLE_IMPORT:-}" ]]; then
    docker run --rm --network none -v "$PORTABLE_IMPORT:/backup:ro" -v "$name-import:/data" \
        -e MATRIX_SERVER_NAME=localhost --entrypoint matrixctl "$image" migrate import
    start "$name-import" ignored
    [[ $(docker exec "$name" matrixctl users list) == original ]]
    echo "Cross-architecture import passed"
    exit 0
fi
start "$name-data" original
docker exec "$name" matrixctl migrate export
if [[ -n "${PORTABLE_EXPORT:-}" ]]; then
    mkdir -p "$PORTABLE_EXPORT"
    docker cp "$name:/backup/matrix-suite.tar" "$PORTABLE_EXPORT/"
    docker cp "$name:/backup/matrix-suite.json" "$PORTABLE_EXPORT/"
fi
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
# Stage a pending scheduled archive, then exercise the original-version helper.
docker run --rm --network none -v "$name-export:/backup" --entrypoint sh "$image" -ec '
    cd /backup
    printf matrix-suite > .scheduled
    cp .scheduled .pending-upload'
retry=(docker run --rm -i --network none -v "$name-config:/offsite:ro" -v "$name-export:/backup")
if "${retry[@]}" --entrypoint python3 "$image" - < deploy/retry-upload.py; then
    echo "Missing repository accepted" >&2
    exit 1
fi
"${retry[@]}" -v "$name-repo:/repository" --entrypoint python3 "$image" - < deploy/retry-upload.py
docker run --rm --network none -v "$name-export:/backup:ro" --entrypoint sh "$image" -ec '
    test ! -e /backup/.pending-upload && test -s /backup/matrix-suite.tar'

offsite "$name-export" check
id=$(offsite "$name-export" list | awk 'length($1)==8 && $1 ~ /^[0-9a-f]+$/ {print $1}')
[[ "$id" =~ ^[0-9a-f]{8}$ ]]
offsite "$name-fetched" fetch "$id"
docker run --rm --network none -v "$name-fetched:/backup:ro" -v "$name-import:/data" \
    -e MATRIX_SERVER_NAME=localhost --entrypoint matrixctl "$image" migrate import
start "$name-import" ignored
[[ $(docker exec "$name" matrixctl users list) == original ]]
echo "Encrypted portable recovery passed"
