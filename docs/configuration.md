# Configuration files

The host directory mapped to `/data` contains the stack's editable configuration. On Unraid with the default template path, open `/mnt/user/appdata/matrix-suite/config` on the host. Docker users can edit the equivalent bind-mounted directory, or inspect a named volume with `docker exec matrix-suite ls /data/config`.

| File under `/data/config/` | Applies to |
|---|---|
| `synapse.yaml` | Synapse server configuration |
| `mas.yaml` | Matrix Authentication Service |
| `livekit.yaml` | LiveKit signaling, media, and TURN |
| `rtc-auth.yaml` | Authorization service environment variables, with string values |
| `rtc-registration.yaml` | Synapse application-service registration shared with MatrixRTC |
| `element-web.yaml` | Element Web's public `config.json` |
| `element-admin.yaml` | Element Admin's public runtime configuration |
| `postgresql.conf` | PostgreSQL settings included by the database's native configuration |

Use the root-only `/data/config-admin/` directory for `nginx-extra.conf`, `nginx.conf`, or `supervisord.conf`. Make each override root-owned and use mode `0644` or stricter. Copy the relevant default from `/data/config-effective/` as root. The extra nginx file adds directives to its server block, including overrides for `client_max_body_size` and `proxy_read_timeout`. The other two files replace the bundled configuration. If an earlier image used a custom native override in `config/`, review it and move it to `config-admin/` before upgrading. The old empty nginx-extra template can be left in place.

The running stack uses image defaults and the installation's Docker or Unraid settings, then merges any YAML overrides. Nested mappings merge recursively. Lists are replaced as a unit. The stack reserves the initialized Matrix server name and relies on its documented loopback service addresses. If you change listeners or backend paths, update the corresponding routes and dependent services together.

Generated settings appear under `/data/config-effective/` on each start. Startup removes the generated previews that earlier images left in `config/effective/`, and keeps any other file there. The YAML previews mask common credential fields and database URLs. Edit the top-level override with just the settings you want to change. Keep secrets in `/data/secrets/` and leave credentials out of public Element settings and nginx snippets. The previews refresh during startup, while your overrides survive restart and image updates. PostgreSQL's native `postgresql.conf` and access rules are under `/data/postgres/`. Prefer the override file for tuning so the database's generated configuration stays intact. The bootstrap process allows 600 seconds for PostgreSQL to finish crash recovery. Set `PGCTLTIMEOUT` in seconds if the host needs more time.

`PUID` and `PGID` optionally set the owner and group for the `config/` directory and the editable filenames in the table. Supply both IDs, or leave both empty to use the existing file ownership. These settings apply to ownership only and use group-writable modes for the editable files. Database, media, keys, secrets and administrator overrides retain their separate ownership.

For example, set the web client's theme by editing `element-web.yaml`.

```yaml
default_theme: dark
```

Restart the container and check its health. For Compose, run `docker compose restart matrix`. For Unraid, choose **Restart** from the container menu.

## Secret overrides

For private YAML settings, use `!secret` with a filename in `/data/secrets/overrides/<service>/`. Create the file as root with mode `0600`. For example, put the Synapse SMTP password in `/data/secrets/overrides/synapse/smtp-pass` and add this to `config/synapse.yaml`.

```yaml
email:
  smtp_pass: !secret smtp-pass
```

The snapshot shows a redacted file reference. Secret references are scoped to the matching service and are unavailable in Element Web and Element Admin, whose browser settings are public.

## Reverse proxy address and federation

To find the immediate peer when Docker or NAT is involved, add `access_log /dev/stdout proxy_peer;` to `config-admin/nginx-extra.conf`, restart, and make a request through NPM. The first address before the arrow in `docker logs matrix-suite` is the peer that Matrix Suite actually sees. Use that address in `MATRIX_PROXY_CIDR` and remove the temporary log directive after checking. Use a single address or `/32` for one IPv4 peer, and verify that the trusted proxy supplies the actual client address. If Docker reports its bridge gateway, keep the HTTP backend restricted to the intended proxy.

If `MATRIX_SERVER_NAME` differs from the hostname in `MATRIX_PUBLIC_URL`, serve `/.well-known/matrix/client` and `/.well-known/matrix/server` on the server-name host as well. The client document needs `m.homeserver.base_url` set to the public URL, with CORS allowed. The federation document needs `m.server` set to the public hostname and HTTPS port, such as `chat.example.org:443`. Keep the Matrix ID domain the same in clients. [Matrix server discovery](https://spec.matrix.org/latest/server-server-api/#resolving-server-names) · [Matrix client discovery](https://spec.matrix.org/latest/client-server-api/#getwell-knownmatrixclient)
