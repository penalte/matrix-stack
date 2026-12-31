"""Disposable OpenID provider for the closed browser test network only."""
import base64
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import secrets
import ssl
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

issuer = "https://id.example.org:18444"
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
pub = key.public_key().public_numbers()
codes = {}
claims = dict(sub="test-user", preferred_username="fixture", name="Fixture User",
              email="fixture@example.org", email_verified=True)


def encode(value):
    if isinstance(value, int):
        value = value.to_bytes((value.bit_length() + 7) // 8, "big")
    elif not isinstance(value, bytes):
        value = json.dumps(value).encode()
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def signed(data):
    now = int(time.time())
    header = encode({"alg": "RS256", "kid": "lab"})
    body = encode(dict(data, iss=issuer, aud="lab", iat=now, exp=now + 300))
    raw = header + "." + body
    return raw + "." + encode(key.sign(raw.encode(), padding.PKCS1v15(), hashes.SHA256()))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, value):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(json.dumps(value).encode())))
        self.end_headers()
        self.wfile.write(json.dumps(value).encode())

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/.well-known/openid-configuration":
            self.send(dict(issuer=issuer, jwks_uri=issuer + "/keys", authorization_endpoint=issuer + "/authorize",
                           token_endpoint=issuer + "/token", userinfo_endpoint=issuer + "/userinfo",
                           response_types_supported=["code"], subject_types_supported=["public"],
                           id_token_signing_alg_values_supported=["RS256"], scopes_supported=["openid", "email", "profile"],
                           token_endpoint_auth_methods_supported=["client_secret_basic"]))
        elif url.path == "/keys":
            self.send(dict(keys=[dict(kty="RSA", alg="RS256", kid="lab", use="sig", e=encode(pub.e), n=encode(pub.n))]))
        elif url.path == "/userinfo":
            self.send(claims)
        elif url.path == "/logout":
            self.send(signed(dict(sub=claims["sub"], jti=secrets.token_hex(16),
                                  events={"http://schemas.openid.net/event/backchannel-logout": {}})))
        elif url.path == "/authorize":
            query = parse_qs(url.query)
            redirect = query["redirect_uri"][0]
            assert redirect.startswith("https://chat.example.org:18443/auth/")
            code = secrets.token_urlsafe(24)
            codes[code] = query
            self.send_response(302)
            self.send_header("Location", redirect + "?" + urlencode(dict(code=code, state=query["state"][0])))
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_error(404)

    def do_POST(self):
        body = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        query = codes.pop(body["code"][0])
        token = dict(claims, auth_time=int(time.time()))
        if "nonce" in query:
            token["nonce"] = query["nonce"][0]
        self.send(dict(access_token="lab", token_type="Bearer", expires_in=300, id_token=signed(token)))


server = ThreadingHTTPServer(("0.0.0.0", 18444), Handler)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain("/lab/cert", "/lab/key")
server.socket = context.wrap_socket(server.socket, server_side=True)
server.serve_forever()
