"""Participant totals only. Never log room names, identities or grants."""
import http.client
import json
from pathlib import Path
import time


def counts(timeout=5):
    import base64
    import hmac
    import urllib.request
    key, secret = next(iter(json.loads(Path("/run/matrix-rtc/livekit.json").read_text())["keys"].items()))

    def encode(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=")

    def obj(value):
        return encode(json.dumps(value).encode())

    raw = obj({"alg": "HS256", "typ": "JWT"}) + b"." + obj(
        {"iss": key, "exp": int(time.time()) + 45, "video": {"roomList": True}})
    token = (raw + b"." + encode(hmac.digest(secret.encode(), raw, "sha256"))).decode()
    request = urllib.request.Request("http://127.0.0.1:7880/twirp/livekit.RoomService/ListRooms",
                                     data=b"{}", headers={"Authorization": "Bearer " + token,
                                                         "Content-Type": "application/json"})
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with client.open(request, timeout=timeout) as response:
        data = json.load(response)
    rooms = data.get("rooms")
    if not isinstance(rooms, list):
        raise ValueError
    participants = 0
    for room in rooms:
        count = room.get("num_participants", room.get("numParticipants"))
        if type(count) is not int or count < 0:
            raise ValueError
        participants += count
    return len(rooms), participants


def query(timeout=5):
    try:
        return counts(timeout)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, StopIteration, http.client.HTTPException):
        return None


def calls(wait=None):
    if wait is not None and (not wait.isdecimal() or not 0 <= int(wait) <= 3600):
        raise SystemExit("Supply a wait of 0 through 3600 seconds")
    end = time.monotonic() + int(wait or 0)
    while True:
        result = query()
        if result is None:
            print("RTC unknown. Could not confirm participant count.", flush=True)
            raise SystemExit(3)
        rooms, participants = result
        print("RTC rooms:", rooms, "participants:", participants,
              "busy" if participants else "idle", flush=True)
        if wait is None or not participants:
            return
        left = end - time.monotonic()
        if left <= 0:
            raise SystemExit(2)
        time.sleep(min(left, 5))
