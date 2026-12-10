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
| `nginx-extra.conf` | Additional directives in the internal nginx server block |
| `nginx.conf` and `supervisord.conf` | Optional full replacements. Copy the corresponding file from `effective/` to start. |

The running stack uses image defaults and the installation's Docker or Unraid settings, then merges any YAML overrides. Nested mappings merge recursively. Lists are replaced as a unit. The stack reserves the initialized Matrix server name and relies on its documented loopback service addresses. If you change listeners or backend paths, update the corresponding routes and dependent services together.

Generated settings appear under `/data/config/effective/` on each start. The YAML previews mask common credential fields and database URLs. Edit the top-level override with just the settings you want to change. Keep secrets in `/data/secrets/` and leave credentials out of public Element settings and nginx snippets. The previews refresh during startup, while your overrides survive restart and image updates. PostgreSQL's native `postgresql.conf` and access rules are under `/data/postgres/`. Prefer the override file for tuning so the database's generated configuration stays intact.

For example, set the web client's theme by editing `element-web.yaml`.

```yaml
default_theme: dark
```

Restart the container and check its health. For Compose, run `docker compose restart matrix`. For Unraid, choose **Restart** from the container menu.
