#!/usr/bin/env bash
# Supervised Suite backups with live PostgreSQL: stop one midway, recover and restore.
set -Eeuo pipefail
trap 'echo "Backup check failed at line $LINENO: $BASH_COMMAND" >&2' ERR
image=${1:-matrix-suite:local}
name="matrix-backup-check-$$"
folder=/backup/scheduled-matrix-suite
cleanup() {
    docker rm -fv "$name" >/dev/null 2>&1 || true
    docker volume rm "$name-data" "$name-backup" "$name-restored" >/dev/null 2>&1 || true
}
trap cleanup EXIT

volume() {
    docker run --rm --network none -v "$name-data:/data" -v "$name-backup:/backup" -v "$name-restored:/restored" \
        --entrypoint sh "$image" -ec "$1"
}

wait_for() {
    local seconds=$1 deadline
    shift
    deadline=$((SECONDS + seconds))
    until "$@"; do
        if ((SECONDS >= deadline)) || [[ $(docker inspect -f '{{.State.Running}}' "$name") != true ]]; then
            docker logs --tail 60 "$name" >&2
            echo "Timed out waiting for: $*" >&2
            exit 1
        fi
        sleep 0.2
    done
}

# Both private copies exist: the partial archive and PostgreSQL's temporary cluster.
archiving() {
    docker exec "$name" sh -c "test -s $folder/.partial-*/matrix-suite.tar && test -d /tmp/matrix-backup-*/postgres" 2>/dev/null
}

completed() {
    docker exec "$name" sh -c "test -e $folder/*Z/.scheduled" 2>/dev/null
}

# Enough data to keep the first archive busy while the container stops.
volume 'umask 077; fallocate -l 3G /data/ballast'
docker run -d --name "$name" --network none -v "$name-data:/data" -v "$name-backup:/backup" \
    -e MATRIX_SERVER_NAME=localhost -e MATRIX_PUBLIC_URL=http://localhost:18080 \
    -e MATRIX_ADMIN_USERNAME=original -e MATRIX_BACKUP_TIME=00:00 "$image" >/dev/null
wait_for 180 archiving
docker stop -t 60 "$name" >/dev/null
if docker diff "$name" | grep '/tmp/matrix-backup-'; then
    echo "A stopped backup left its database copy behind" >&2
    exit 1
fi
volume "test -z \"\$(find $folder -mindepth 1 -maxdepth 1 -type d)\""

# A forced kill cannot clean up. The next scheduled rotation removes what it left.
volume "rm /data/ballast
    cd $folder
    umask 077
    mkdir .partial-killed00 tmpkilled00 operator
    touch .partial-killed00/matrix-suite.tar tmpkilled00/matrix-suite.tar operator/notes"
docker start "$name" >/dev/null
wait_for 180 completed
docker exec "$name" matrixctl backup status --deep
docker exec "$name" matrixctl metrics | grep -Fx 'matrix_stack_worker_up{role="matrix-suite",worker="scheduler"} 1'
docker exec "$name" sh -ec "test ! -e $folder/.partial-killed00 && test ! -e $folder/tmpkilled00
    test -e $folder/operator/notes && test -z \"\$(find /tmp -name 'matrix-backup-*')\""
[[ $(docker logs "$name" 2>&1) == *"Verified scheduled backup"* ]]
docker stop -t 60 "$name" >/dev/null
docker rm "$name" >/dev/null

# Restore the scheduled archive into an empty volume and check the original user.
volume "cp $folder/*Z/matrix-suite.* /restored/"
docker volume rm "$name-data" >/dev/null
docker run --rm --network none -v "$name-restored:/backup:ro" -v "$name-data:/data" --entrypoint matrixctl "$image" restore
docker run -d --name "$name" --network none -v "$name-data:/data" \
    -e MATRIX_SERVER_NAME=localhost -e MATRIX_PUBLIC_URL=http://localhost:18080 "$image" >/dev/null
healthy() { [[ $(docker inspect -f '{{.State.Health.Status}}' "$name") == healthy ]]; }
wait_for 180 healthy
[[ $(docker exec "$name" matrixctl users list) == original ]]
echo "Scheduled Suite backup, interrupted cleanup and restore passed"
