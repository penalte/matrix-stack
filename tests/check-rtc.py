import base64
import json
import os
import socket
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


INTERNAL_ORIGIN = "http://127.0.0.1:8080"
PUBLIC_ORIGIN = urlsplit(os.environ["MATRIX_PUBLIC_URL"])
PUBLIC_RTC = f"ws://{PUBLIC_ORIGIN.netloc}/livekit/sfu"
TOKEN = os.environ["MATRIX_TEST_ACCESS_TOKEN"]


def post(path, body, authenticated=True):
    headers = {"Content-Type": "application/json"}
    if authenticated:
        headers["Authorization"] = f"Bearer {TOKEN}"
    request = Request(INTERNAL_ORIGIN + path, json.dumps(body).encode(), headers=headers)
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def assert_join_grant(token):
    payload = token.split(".")[1]
    decoded = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
    grant = json.loads(decoded)["video"]
    assert grant["roomJoin"] and grant["room"], "LiveKit returned no room join grant"


# The public port is bound only on the Docker host. Neither token request
# should need public loopback to create a room or verify the local OpenID token.
try:
    with socket.create_connection((PUBLIC_ORIGIN.hostname, PUBLIC_ORIGIN.port), timeout=1):
        raise AssertionError("The published test origin is reachable inside the container")
except OSError:
    pass

room = post("/_matrix/client/v3/createRoom", {"visibility": "private"})["room_id"]
current = post("/_matrix/client/v1/rtc/livekit/get_token", {
    "url": PUBLIC_RTC, "room_id": room, "slot_id": "m.call#room", "member_id": "smoke-device",
})
assert_join_grant(current["jwt"])

mxid = quote("@smoke:localhost", safe="")
openid = post(f"/_matrix/client/v3/user/{mxid}/openid/request_token", {})
legacy = post("/livekit/jwt/sfu/get", {
    "room": room, "openid_token": openid, "device_id": "smoke-device",
}, authenticated=False)
assert legacy["url"] == PUBLIC_RTC
assert_join_grant(legacy["jwt"])
print("Both MatrixRTC endpoints issued LiveKit room tokens without public loopback")
