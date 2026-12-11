# Configuration

Both images take their deployment settings from environment variables and keep everything else under `/data`. This page lists the variables, the editable files and the secrets for each image.

## Environment variables

### matrix-suite

| Variable | Required | Description |
|---|---|---|
| `MATRIX_SERVER_NAME` | Yes | Domain in Matrix IDs, such as `chat.example.org` for `@alice:chat.example.org`. Fixed after the first start. |
| `MATRIX_PUBLIC_URL` | Yes | HTTPS origin that the reverse proxy serves, such as `https://chat.example.org`. No path. |
| `MATRIX_RTC_URL` | No | HTTPS origin of matrix-rtc, such as `https://rtc.example.org`. It must use a different hostname or port from `MATRIX_PUBLIC_URL`. Leave empty to run without calls. |
| `MATRIX_RTC_INTERNAL_URL` | No | Direct address Synapse uses for matrix-rtc, such as `http://matrix-rtc:8080` on a shared Docker network. Defaults to `MATRIX_RTC_URL`. |
| `MATRIX_PROXY_CIDR` | No | Address or network of the reverse proxy, trusted for the client address in `X-Forwarded-For`. See [Reverse proxy address](#reverse-proxy-address). |
| `PUID`, `PGID` | No | Owner and group of the editable files in `/data/config`. Set both or neither. |
| `MATRIX_TURN_HOST` | No | coturn host for Element's legacy one-to-one calls. Needs `/data/secrets/turn`. |
| `MATRIX_TURN_UDP_PORT`, `MATRIX_TURN_TLS_PORT` | With TURN | coturn's UDP and TLS ports. Set at least one. |
| `MATRIX_OIDC_ISSUER` | No | Exact issuer URL of Pocket ID or another OpenID Connect provider. |
| `MATRIX_OIDC_CLIENT_ID` | With OIDC | Client ID at the provider. Needs `/data/secrets/oidc`. |
| `MATRIX_OIDC_NAME` | No | Name on the sign-in button. Defaults to `Pocket ID`. |
| `PGCTLTIMEOUT` | No | Seconds PostgreSQL may take to finish crash recovery at startup. Defaults to `600`. |

### matrix-rtc

| Variable | Required | Description |
|---|---|---|
| `MATRIX_SERVER_NAME` | Yes | The homeserver's server name, exactly as on matrix-suite. |
| `MATRIX_PUBLIC_URL` | Yes | The homeserver's public HTTPS origin. |
| `MATRIX_RTC_URL` | Yes | HTTPS origin that the reverse proxy serves for this container. Must match matrix-suite's value. |
| `MATRIX_INTERNAL_URL` | No | Direct address for the homeserver, such as `http://matrix-suite:8080` on a shared Docker network. Defaults to `MATRIX_PUBLIC_URL`. |
| `MATRIX_RTC_NODE_IP` | No | Public IP address that call clients connect to. LiveKit discovers it automatically when empty. |
| `PUID`, `PGID` | No | Owner and group of the editable files in `/data/config`. Set both or neither. |
| `MATRIX_TURN_HOST` | No | coturn host that LiveKit offers to clients behind strict firewalls. Needs `/data/secrets/turn`. |
| `MATRIX_TURN_UDP_PORT`, `MATRIX_TURN_TLS_PORT` | With TURN | coturn's UDP and TLS ports. Set at least one. |

For local testing, both images accept `http://localhost` origins.

## The data directory

| Path under `/data` | Contents | Who edits it |
|---|---|---|
| `config/` | YAML overrides merged over the image defaults | You |
| `config-admin/` | Native nginx and supervisord overrides, root only | Administrators |
| `config-effective/` | Redacted previews of the generated configuration, refreshed on each start | Read only |
| `secrets/` | Generated and supplied secrets, root only | Rarely, as root |

matrix-suite also keeps PostgreSQL, Synapse's media and signing key, and the initialized server name under `/data`.

## Editable overrides

Each image creates its override files on first start. Edit one with just the settings you want to change, then restart the container.

| File in `config/` | Image | Applies to |
|---|---|---|
| `synapse.yaml` | matrix-suite | Synapse |
| `mas.yaml` | matrix-suite | Matrix Authentication Service |
| `rtc-registration.yaml` | matrix-suite | Synapse's registration of matrix-rtc, created when `MATRIX_RTC_URL` is set |
| `element-web.yaml` | matrix-suite | Element Web's public `config.json` |
| `element-admin.yaml` | matrix-suite | Element Admin's public settings |
| `postgresql.conf` | matrix-suite | PostgreSQL, included by its native configuration |
| `livekit.yaml` | matrix-rtc | LiveKit |
| `rtc-auth.yaml` | matrix-rtc | lk-jwt-service environment variables, as string values |

Nested mappings merge recursively and lists replace the default as a whole. For example, to make Element Web default to the dark theme, put this in `element-web.yaml`:

```yaml
default_theme: dark
```

The images rely on their documented loopback addresses and reserve the initialized server name. If you change a listener or a backend path, change every service that depends on it.

Keep the application-service tokens in `secrets/rtc-as` and `secrets/rtc-hs`. matrix-suite refuses an `rtc-registration.yaml` that overrides them, because matrix-rtc reads the same files.

### Native overrides

For nginx and supervisord, put a file in `config-admin/`. Make it root-owned with mode `0644` or stricter, starting from the matching preview in `config-effective/`.

- `nginx-extra.conf` adds directives to the server block, such as `client_max_body_size` or `proxy_read_timeout`.
- `nginx.conf` and `supervisord.conf` replace the bundled file.

### Previews

On each start, both images write the generated configuration to `config-effective/`. The previews hide credentials, tokens and database URLs, so you can read them without exposing secrets. Review a preview before sharing it.

## Secrets

`/data/secrets/` is owned by root with mode `0700`. Create any file you supply as root with mode `0600`.

| File | Image | Source |
|---|---|---|
| `synapse-db`, `synapse-macaroon`, `mas-db`, `synapse-mas`, `mas-encryption`, `mas-rsa.pem` | matrix-suite | Generated on first start |
| `rtc-as`, `rtc-hs` | matrix-suite | Generated on first start |
| `rtc-as`, `rtc-hs` | matrix-rtc | Copied from matrix-suite. See [Deployment](deployment.md#3-copy-the-call-tokens) |
| `livekit-api` | matrix-rtc | Generated on first start |
| `turn` | Either | You supply coturn's shared secret |
| `oidc` | matrix-suite | You supply the OIDC client secret |

### Secrets in overrides

To use a private value in a YAML override, put it in `/data/secrets/overrides/<file>/`, where `<file>` is the override's name without `.yaml`. Then refer to it with `!secret`. For example, store Synapse's SMTP password in `/data/secrets/overrides/synapse/smtp-pass` and add to `config/synapse.yaml`:

```yaml
email:
  smtp_pass: !secret smtp-pass
```

The preview shows a redacted reference. `element-web.yaml` and `element-admin.yaml` cannot use secrets, because browsers download those settings.

## File ownership

`PUID` and `PGID` set the owner of `config/` and the editable files in it, with group-writable modes. Unraid uses `99` and `100`. They change file ownership only: each service still runs under its own account, and databases, media, keys, secrets and `config-admin/` keep their own owners. Avoid recursive permission changes on the data directory.

## Sign-in

### Local accounts

Public registration is off. Create accounts with MAS, adding `--admin` for an administrator:

```sh
docker exec -it matrix-suite mas-cli manage register-user --config /run/matrix-suite/mas.json
```

### Pocket ID and other OpenID Connect providers

1. In the provider, create a confidential client with the callback `https://chat.example.org/auth/upstream/callback/01KF5QNHKZBS6DVJN4WQMX68AG`, using your public URL. It needs the `openid`, `profile` and `email` scopes.
2. Put the client secret in `/data/secrets/oidc`.
3. Set `MATRIX_OIDC_ISSUER` to the provider's exact issuer URL and `MATRIX_OIDC_CLIENT_ID` to the client ID, then restart.

## Reverse proxy address

Behind a reverse proxy, matrix-suite sees the proxy's address unless `MATRIX_PROXY_CIDR` trusts it. Without it, per-IP rate limits treat all clients as one.

To find the address the container actually sees:

1. Add `access_log /dev/stdout proxy_peer;` to `config-admin/nginx-extra.conf` and restart.
2. Make a request through the proxy. The first address before the arrow in `docker logs matrix-suite` is the peer.
3. Set `MATRIX_PROXY_CIDR` to that address, such as `172.18.0.5` or `172.18.0.5/32`, and remove the log line.

Trust only a proxy that sets the real client address. If Docker reports its bridge gateway as the peer, keep the HTTP port reachable only from the proxy.

## Server name and discovery

If `MATRIX_SERVER_NAME` differs from the hostname in `MATRIX_PUBLIC_URL`, also serve discovery on the server-name host:

- `/.well-known/matrix/client` with `m.homeserver.base_url` set to the public URL, CORS allowed, and, if you use calls, the `org.matrix.msc4143.rtc_foci` entry from matrix-suite's own copy.
- `/.well-known/matrix/server` with `m.server` set to the public hostname and port, such as `chat.example.org:443`.

[Client discovery](https://spec.matrix.org/latest/client-server-api/#getwell-knownmatrixclient) · [Server discovery](https://spec.matrix.org/latest/server-server-api/#resolving-server-names)
