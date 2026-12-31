#!/usr/bin/env bash
# One local webhook, no public listeners. Exercise registration alongside RTC.
set -euo pipefail
lab=matrix-hookshot-$$
image=matrix-suite:ci
cleanup() {
    docker rm -fv "$lab" "$lab-hook" >/dev/null 2>&1 || true
    docker volume rm "$lab-data" "$lab-bridge" >/dev/null 2>&1 || true
    docker network rm "$lab" >/dev/null 2>&1 || true
}
trap cleanup EXIT
docker network create --internal "$lab" >/dev/null
wait_ready() {
    for _ in {1..100}; do
        if [[ $(docker inspect -f '{{.State.Health.Status}}' "$lab") == healthy ]]; then return; fi
        if [[ $(docker inspect -f '{{.State.Running}}' "$lab") != true ]]; then break; fi
        sleep 2
    done
    exit 1
}
docker run -d --name "$lab" --network "$lab" --network-alias matrix-suite -v "$lab-data:/data" \
    -e MATRIX_SERVER_NAME=chat.example.org -e MATRIX_PUBLIC_URL=https://chat.example.org \
    -e MATRIX_RTC_URL=https://rtc.example.org -e MATRIX_ADMIN_USERNAME=operator "$image" >/dev/null
wait_ready
room=$(docker exec -i "$lab" python - <<'PY'
from pathlib import Path
import requests
url = "http://127.0.0.1:8080/_matrix/client/v3/"
password = Path("/data/secrets/initial-admin-password").read_text().strip()
session = requests.post(url + "login", json={"type":"m.login.password","identifier":{"type":"m.id.user","user":"operator"},
                                           "password":password}).json()
Path("/tmp/lab-access").write_text(session["access_token"])
print(requests.post(url + "createRoom",headers={"Authorization":"Bearer "+session["access_token"]},
                    json={"visibility":"private","preset":"trusted_private_chat"}).json()["room_id"])
PY
)
docker run --rm -i --network none -v "$lab-bridge:/private" -v "$lab-data:/data" --entrypoint python "$image" \
    - /private/hook chat.example.org "$room" @operator:chat.example.org <deploy/hookshot/prepare.py
docker run --rm --network none -v "$lab-bridge:/private" -v "$lab-data:/data" --entrypoint sh "$image" \
    -ec 'install -m 600 /private/hook/registration.yml /data/appservices/hookshot.yaml'
docker restart -t 60 "$lab" >/dev/null
wait_ready
services=$(docker exec "$lab" matrixctl bridges list)
[[ "$services" == *matrix-hookshot* && "$services" == *lk-jwt-service* ]]
bridge=$(awk '/image:/{print $2}' deploy/hookshot/compose.yaml)
docker run -d --name "$lab-hook" --network "$lab" --network-alias hookshot \
    --mount "type=volume,source=$lab-bridge,target=/data,volume-subpath=hook" "$bridge" >/dev/null
docker run --rm -i --network "$lab" -v "$lab-bridge:/private:ro" --entrypoint python "$image" - <<'PY'
import requests, time
for _ in range(60):
    try:
        requests.get("http://hookshot:9000/",timeout=2)
        break
    except requests.ConnectionError:
        time.sleep(1)
else:
    raise SystemExit("Hookshot listener did not start")
PY
docker exec -i "$lab" python - "$room" <<'PY'
import requests, sys, time
from pathlib import Path
url = "http://127.0.0.1:8080/_matrix/client/v3/rooms/" + sys.argv[1]
headers = {"Authorization":"Bearer "+Path("/tmp/lab-access").read_text()}
reply = requests.post(url+"/invite",json={"user_id":"@hookshot:chat.example.org"},headers=headers)
reply.raise_for_status()
for _ in range(40):
    if "@hookshot:chat.example.org" in requests.get(url+"/joined_members",headers=headers).json()["joined"]:
        break
    time.sleep(1)
else:
    raise SystemExit("Bridge did not join the room")
PY
docker run --rm -i --network "$lab" -v "$lab-bridge:/private:ro" --entrypoint python "$image" - <<'PY'
import json, requests
with open("/private/hook/config.yml") as stream:
    hook = json.load(stream)["connections"][0]["stateKey"]
reply = requests.post("http://hookshot:9000/webhook/"+hook,json={"text":"Delivery fixture"},timeout=30)
assert reply.ok, reply.status_code
PY
docker exec -i "$lab" python - "$room" <<'PY'
from pathlib import Path
import requests, sys, time
for _ in range(25):
    result = requests.get("http://127.0.0.1:8080/_matrix/client/v3/rooms/"+sys.argv[1]+"/messages?dir=b",
                          headers={"Authorization":"Bearer "+Path("/tmp/lab-access").read_text()}).json()
    if any("Delivery fixture" in event["content"].get("body","") for event in result["chunk"]):
        print("Private Hookshot delivery passed alongside RTC")
        break
    time.sleep(1)
else:
    raise SystemExit("Webhook message missing")
PY
