#!/usr/bin/env bash
# Build the fork from the exact source revision of the pinned x86 image.
set -euo pipefail
cd "$(dirname "$0")/.."
case "$(uname -m)" in
  aarch64|arm64) ;;
  *) echo "Use a native Linux ARM64 host or the ARM64 workflow." >&2; exit 1 ;;
esac
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
file=images/matrix-suite/Dockerfile
mas=$(awk '$4=="mas" && $1=="FROM" { print $2 }' "$file")
revision=$(docker buildx imagetools inspect "$mas" --format '{{index .Image.Config.Labels "org.opencontainers.image.revision"}}')
[[ "$revision" =~ ^[a-f0-9]{40}$ ]]
version=${mas##*/}
version=${version#*:}
version=${version%@*}
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+-penalte\.[0-9]+$ ]]
git init -q "$work/mas"
git -C "$work/mas" fetch --depth 1 https://github.com/penalte/matrix-authentication-service.git "$revision"
git -C "$work/mas" checkout -q --detach FETCH_HEAD
[[ $(git -C "$work/mas" rev-parse HEAD) == "$revision" ]]
docker build --platform linux/arm64 --build-arg "VERGEN_GIT_DESCRIBE=v$version" \
    -t "local/mas-arm64:$revision" "$work/mas"
docker run --rm "local/mas-arm64:$revision" --version
sed "s|^FROM .* AS mas$|FROM local/mas-arm64:$revision AS mas|" "$file" > "$work/Dockerfile"
release=$(sed -n 's|^MATRIX_IMAGE=.*:||p' deploy/matrix-suite/.env.example)
for role in matrix-suite matrix-rtc; do
    recipe="$work/Dockerfile"
    if [[ "$role" == matrix-rtc ]]; then recipe=images/matrix-rtc/Dockerfile; fi
    docker build --platform linux/arm64 -f "$recipe" --build-arg "VERSION=$release" \
        --build-arg "REVISION=$(git rev-parse HEAD)" -t "$role:arm64" .
    [[ $(docker image inspect "$role:arm64" --format '{{.Architecture}}') == arm64 ]]
done
bash tests/smoke.sh matrix-suite:arm64 matrix-rtc:arm64
bash tests/check-infrastructure.sh matrix-suite:arm64
