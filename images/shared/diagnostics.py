"""Read-only checks of configured, public Matrix origins."""
from datetime import datetime, timezone
import http.client
import json
import socket
import ssl

from environment import origin, server_name


def probe(endpoint, path, expected=None):
    host = endpoint.hostname
    try:
        socket.getaddrinfo(host, endpoint.port, type=socket.SOCK_STREAM)
        print(f"DNS OK {host}")
        cls = http.client.HTTPSConnection if endpoint.scheme == "https" else http.client.HTTPConnection
        connection = cls(host, endpoint.port, timeout=6)
        try:
            connection.connect()
            if endpoint.scheme == "https":
                expiry = ssl.cert_time_to_seconds(connection.sock.getpeercert()["notAfter"])
                days = int((expiry - datetime.now(timezone.utc).timestamp()) // 86400)
                print(f"TLS OK {host}, expires in {days} days")
            connection.request("GET", path)
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}")
            if expected and not expected(json.loads(response.read(1048576))):
                raise ValueError("unexpected discovery response")
        finally:
            connection.close()
        print(f"OK {host}{path}")
        return True
    except (OSError, ValueError, TypeError, AttributeError, http.client.HTTPException) as error:
        print(f"Failed {host}{path} ({type(error).__name__})")
        return False


def public_checks():
    from environment import Origin
    public = origin("MATRIX_PUBLIC_URL")
    rtc = origin("MATRIX_RTC_URL", required=False)
    name = server_name()
    discovery = public if name == public.hostname else Origin("https", name, name, 443)

    def valid_client(data):
        if data.get("m.homeserver", {}).get("base_url", "").rstrip("/") != public.url:
            return False
        return not rtc or any(item.get("livekit_service_url", "").rstrip("/") == rtc.url + "/livekit/jwt"
                              for item in data.get("org.matrix.msc4143.rtc_foci", []))

    results = [
        probe(discovery, "/.well-known/matrix/client", valid_client),
        probe(public, "/_matrix/client/versions", lambda data: bool(data.get("versions"))),
        probe(public, "/auth/.well-known/openid-configuration",
              lambda data: data.get("issuer", "").rstrip("/") == public.url + "/auth"),
    ]
    if rtc:
        results.append(probe(rtc, "/livekit/jwt/healthz"))
    if not all(results):
        raise SystemExit("Public checks failed. Check split DNS, TLS and reverse proxy routes.")
