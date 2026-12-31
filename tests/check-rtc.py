"""Request LiveKit tokens through both MatrixRTC paths without public loopback.

Runs inside the matrix-suite container during the smoke test. The two
containers reach each other only through their internal addresses, so a valid
token shows that every hop works without the public URLs.
"""

import base64
import json
import os
import socket
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


SUITE = os.environ["MATRIX_SUITE_INTERNAL"]
RTC = os.environ["MATRIX_RTC_INTERNAL"]
PUBLIC_RTC = os.environ["MATRIX_RTC_URL"].replace("http", "ws", 1) + "/livekit/sfu"
TOKEN = os.environ["MATRIX_TEST_ACCESS_TOKEN"]
USER = "@smoke:localhost"


def request(url, body, headers):
    return Request(url, json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers})


def post(url, body, token=TOKEN):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with urlopen(request(url, body, headers), timeout=15) as response:
        return json.load(response)


def status(url, body, headers):
    try:
        with urlopen(request(url, body, headers), timeout=15) as response:
            return response.status
    except HTTPError as error:
        return error.code


def assert_join_grant(token):
    payload = token.split(".")[1]
    grant = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["video"]
    assert grant["roomJoin"] and grant["room"], "LiveKit returned no room join grant"


# The public ports exist only on the Docker host.
for variable in ("MATRIX_PUBLIC_URL", "MATRIX_RTC_URL"):
    public = urlsplit(os.environ[variable])
    try:
        with socket.create_connection((public.hostname, public.port), timeout=1):
            raise AssertionError(f"{variable} is reachable inside the container")
    except OSError:
        pass

room = post(f"{SUITE}/_matrix/client/v3/createRoom", {"visibility": "private"})["room_id"]
call = {"url": PUBLIC_RTC, "room_id": room, "slot_id": "m.call#room", "member_id": "smoke-device"}

# Current clients ask the homeserver, and Synapse forwards the request to
# matrix-rtc with its application-service token.
assert_join_grant(post(f"{SUITE}/_matrix/client/v1/rtc/livekit/get_token", call)["jwt"])

# matrix-rtc refuses the same request when it does not come from Synapse.
for headers in ({}, {"Authorization": "Bearer not-the-hs-token", "X-Matrix-User-Identifier": USER}):
    code = status(f"{RTC}/_matrix/client/v1/rtc/livekit/get_token", call, headers)
    assert code == 401, f"matrix-rtc answered {code} without Synapse's token"

# Older clients send an OpenID token, which matrix-rtc verifies with the homeserver.
openid = post(f"{SUITE}/_matrix/client/v3/user/{quote(USER, safe='')}/openid/request_token", {})
legacy = post(f"{RTC}/livekit/jwt/sfu/get",
              {"room": room, "openid_token": openid, "device_id": "smoke-device"}, token=None)
assert legacy["url"] == PUBLIC_RTC, legacy["url"]
assert_join_grant(legacy["jwt"])
# Schedule a leave for a client which never connects and delegate it to the authorizer.
if os.getenv("MATRIX_TEST_DELAY"):
    import time
    member = f"{SUITE}/_matrix/client/v3/rooms/{quote(room, safe='')}/state/org.matrix.msc3401.call.member/{quote(USER)}"
    headers = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
    put = Request(member + "?org.matrix.msc4140.delay=5000", b"{}", headers=headers, method="PUT")
    with urlopen(put, timeout=10) as response:
        delay = json.load(response)["delay_id"]
    assert status(f"{SUITE}/_matrix/client/unstable/io.element.msc4195/rtc/livekit/delegate_delayed_leave",
                  {**call, "delay_id": delay}, headers) in (200, 202, 204)
    for _ in range(25):
        try:
            with urlopen(Request(member, headers=headers), timeout=5) as response:
                assert json.load(response) == {}
                break
        except HTTPError as error:
            if error.code != 404:
                raise
        time.sleep(1)
    else:
        raise AssertionError("Missing delayed leave")
    post(f"{SUITE}/_matrix/client/v3/rooms/{quote(room, safe='')}/leave", {})
    assert status(f"{SUITE}/_matrix/client/v1/rtc/livekit/get_token", call, headers) in (401, 403, 404)
print("Both MatrixRTC token paths work across the two containers without public loopback")
