# Deployment

This guide sets up chat on a homeserver host and calls on a separate call host, such as a small VPS. The examples use:

| Hostname | Serves | Runs on |
|---|---|---|
| `chat.example.org` | Matrix, sign-in, Element Web or Sable, Ketesa or Element Admin | Homeserver host, with matrix-suite |
| `rtc.example.org` | Call signaling and call tokens | Call host, with matrix-rtc |

Calls need their own hostname even when both containers run on one machine, so call traffic never loops through the homeserver's address. [One host](#running-both-on-one-host) covers that setup.

## Requirements

- Docker Engine with Compose v2 on each host, or Unraid's Docker Manager ([Unraid guide](unraid.md)).
- An HTTPS reverse proxy in front of each container, such as Nginx Proxy Manager or Caddy, with WebSocket support.
- A call host with a public IP address. It receives `30001/tcp` and `30002/udp` from the internet.
- HTTPS connectivity in both directions: matrix-suite calls `https://rtc.example.org`, and matrix-rtc calls `https://chat.example.org`.

## 1. DNS

| Record | Points to |
|---|---|
| `chat.example.org` | Your homeserver's reverse proxy, or a Cloudflare Tunnel that ends there |
| `rtc.example.org` | The call host's public IP address |

If Cloudflare manages the zone, set `rtc.example.org` and any TURN hostname to **DNS only**. Cloudflare's proxy cannot carry call media or TURN.

## 2. Start matrix-suite on the homeserver host

```sh
cd deploy/matrix-suite
cp .env.example .env
```

Set `MATRIX_SERVER_NAME`, `MATRIX_PUBLIC_URL=https://chat.example.org` and `MATRIX_RTC_URL=https://rtc.example.org` in `.env`. The [configuration reference](configuration.md) lists every option. Then start it:

```sh
docker compose up -d
docker compose logs -f
```

Forward `https://chat.example.org` to the container's HTTP port, `8080` by default, with WebSockets enabled and proxy caching off. matrix-suite routes `/_matrix/`, `/.well-known/matrix/`, `/auth/` and `/admin/` itself. Set `MATRIX_PROXY_CIDR` so rate limits see real client addresses ([finding the proxy address](configuration.md#reverse-proxy-address)).

To keep administration private, restrict `/admin/`, `/_synapse/admin/` and `/auth/api/admin/` to your management network at the proxy. MAS and Synapse still check each user's permissions.

Create the first administrator while password sign-in is enabled. Before switching to [provider-only sign-in](configuration.md#changing-how-sign-in-works), verify administrator access through the provider in another browser.

```sh
docker exec -it matrix-suite mas-cli manage register-user --admin --config /run/matrix-suite/mas.json
```

## 3. Copy the call tokens

The first start of matrix-suite creates two application-service tokens, `rtc-as` and `rtc-hs`, in `data/secrets/`. matrix-rtc needs identical copies. It refuses to start until they exist.

Copy them over SSH. The secrets directory is root-only on both hosts.

```sh
# On the homeserver host, from deploy/matrix-suite
sudo tar -C data/secrets -cf - rtc-as rtc-hs | ssh admin@rtc.example.org \
  'sudo install -d -m 700 /opt/matrix-rtc/data/secrets && sudo tar -C /opt/matrix-rtc/data/secrets -xf -'
```

Adjust the destination to the call host's data path. Read [Security model](#security-model) before you copy them: these tokens let the call host act for your users.

## 4. Start matrix-rtc on the call host

```sh
cd deploy/matrix-rtc
cp .env.example .env
```

Use the same `MATRIX_SERVER_NAME`, `MATRIX_PUBLIC_URL` and `MATRIX_RTC_URL` as on the homeserver, and set `MATRIX_DATA_PATH` to the directory that received the tokens. Then start it:

```sh
docker compose up -d
docker compose logs -f
```

## 5. Publish the call service

Forward `https://rtc.example.org` to the container's HTTP port, `8080` on loopback by default, with WebSockets enabled.

With Caddy, which supports WebSockets automatically:

```caddyfile
rtc.example.org {
    reverse_proxy 127.0.0.1:8080
}
```

With Nginx Proxy Manager, add a proxy host for `rtc.example.org` that forwards to the container, then turn on **Websockets Support** and **Force SSL**. If NPM runs in a container on the same host, bind `MATRIX_HTTP_BIND` to an address NPM can reach, or put both on one Docker network and forward to `matrix-rtc:8080`.

matrix-rtc serves only call signaling, call tokens and Synapse's forwarded token requests. Every other path returns 404.

## 6. Open the call host's firewall

| Port | Purpose |
|---|---|
| `80/tcp`, `443/tcp` | Reverse proxy and certificate renewal |
| `30001/tcp` | LiveKit media over TCP |
| `30002/udp` | LiveKit media over UDP |

Open the same ports in any provider firewall, such as a cloud security group. Keep the container's HTTP port off the internet. The compose file binds it to loopback. [LiveKit ports](https://docs.livekit.io/transport/self-hosting/ports-firewall/)

LiveKit discovers its public address at startup. If it picks the wrong one, set `MATRIX_RTC_NODE_IP` to the address clients should use.

## 7. Verify

```sh
curl -fsS -o /dev/null -w '%{http_code}\n' https://rtc.example.org/livekit/jwt/healthz
curl -fsS https://chat.example.org/.well-known/matrix/client
```

The first command prints `200`. The second lists `https://rtc.example.org/livekit/jwt` under `org.matrix.msc4143.rtc_foci`. Both containers should report `healthy` in `docker ps`.

Open the [selected web client](configuration.md#web-client) at `https://chat.example.org/` and verify sign-in. Then start a video call in the web client or Element X between two accounts on different networks, such as Wi-Fi and mobile data. If the call connects but has no audio or video, the media ports are blocked or LiveKit advertises the wrong address.

## TURN relay

Most clients reach LiveKit's media ports directly. Clients behind strict firewalls need a TURN relay, such as an existing coturn server with `use-auth-secret` enabled.

Set `MATRIX_TURN_HOST` and one or both of `MATRIX_TURN_UDP_PORT` and `MATRIX_TURN_TLS_PORT`, and put coturn's `static-auth-secret` in `data/secrets/turn`.

- On **matrix-rtc**, LiveKit gives the relay to call clients.
- On **matrix-suite**, Synapse gives it to Element's legacy one-to-one calls.

Configure it on both containers if you use both kinds of call. [LiveKit external TURN](https://github.com/livekit/livekit/blob/v1.14.0/config-sample.yaml#L104-L129)

## Running both on one host

matrix-rtc can run next to matrix-suite, for example on the same Unraid server.

- Give it its own hostname, `rtc.example.org`, served by your reverse proxy like the chat hostname.
- Use a different host HTTP port, such as `8081`.
- Forward `30001/tcp` and `30002/udp` from your router to the host.

Both containers still reach each other through their public URLs. To keep that traffic local, put both on one user-defined Docker network and set:

| Container | Variable | Value |
|---|---|---|
| matrix-suite | `MATRIX_RTC_INTERNAL_URL` | `http://matrix-rtc:8080` |
| matrix-rtc | `MATRIX_INTERNAL_URL` | `http://matrix-suite:8080` |

Clients keep using the public URLs.

## Security model

Each image's health check covers only its own services. If matrix-rtc stops, calls fail while chat keeps working.

### What each host holds

The homeserver host holds the databases, signing keys, media and all generated secrets. The call host holds its LiveKit API secret, the optional TURN secret and the two application-service tokens. In encrypted rooms, Element encrypts call media end to end, so the call host forwards it without being able to read it.

### The application-service tokens

| Token | Used by | Purpose |
|---|---|---|
| `rtc-hs` | Synapse, sending to matrix-rtc | Proves that a forwarded call-token request comes from your homeserver |
| `rtc-as` | matrix-rtc, sending to Synapse | Checks that a caller has joined the room, and schedules the "left the call" event for users who disconnect |

Synapse lets an application service act as any user in its namespace, which here is every user on your homeserver. **Anyone who obtains `rtc-as` can act as any of your users**: join rooms, send messages and read room history that is not end-to-end encrypted. Encrypted messages stay protected because their keys live on users' devices. Element Server Suite registers the same service with the same reach.

Secure the call host like the homeserver: SSH keys only, automatic security updates, few other services, and the default root-only `data/secrets/`.

### Limit where `rtc-as` works

Optionally, make Synapse accept `rtc-as` only from the call host. Add its address to `data/config/rtc-registration.yaml` on matrix-suite and restart:

```yaml
ip_range_whitelist:
  - 203.0.113.10/32
```

This works only when Synapse sees the call host's real address. Set `MATRIX_PROXY_CIDR`, and make sure every proxy in front of matrix-suite, including a Cloudflare Tunnel, passes the client address on. If calls fail after this change, check the addresses in Synapse's log.

### Rotate the tokens

If the call host may be compromised, replace both tokens:

1. Stop both containers. As root on the homeserver, replace each of `data/secrets/rtc-as` and `data/secrets/rtc-hs` with a separate value generated by `openssl rand -hex 32`. Keep mode 0600. Start matrix-suite.
2. Copy the new tokens to matrix-rtc as in [step 3](#3-copy-the-call-tokens) and restart it.

## Backups

Stop matrix-suite and back up its whole data directory. It holds PostgreSQL, the server's signing key, sign-in keys and media. Keep the backup private and test restoring it to a fresh directory. Losing the signing key or the databases breaks the server for its users and for federation.

matrix-rtc keeps only settings and secrets. Back up its entire data directory, including hidden files and `secrets/livekit-api`. Its shared tokens can be copied again from matrix-suite.

Before upgrading, keep the previous image tag and a matching backup. A database schema change can require restoring that backup before the older image runs again.

## Docker Engine without Compose

```sh
docker run -d --name matrix-suite --restart unless-stopped --stop-timeout 60 \
  -e MATRIX_SERVER_NAME=chat.example.org \
  -e MATRIX_PUBLIC_URL=https://chat.example.org \
  -e MATRIX_RTC_URL=https://rtc.example.org \
  -p 127.0.0.1:8080:8080/tcp \
  -v /srv/matrix-suite:/data \
  ghcr.io/penalte/matrix-suite:0.2.7
```

```sh
docker run -d --name matrix-rtc --restart unless-stopped --stop-timeout 60 \
  -e MATRIX_SERVER_NAME=chat.example.org \
  -e MATRIX_PUBLIC_URL=https://chat.example.org \
  -e MATRIX_RTC_URL=https://rtc.example.org \
  -p 127.0.0.1:8080:8080/tcp -p 30001:30001/tcp -p 30002:30002/udp \
  -v /srv/matrix-rtc:/data \
  ghcr.io/penalte/matrix-rtc:0.2.7
```
