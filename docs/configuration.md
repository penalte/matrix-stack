# Configuration

Both images take their deployment settings from environment variables and keep everything else under `/data`. This page lists the variables, the editable files and the secrets for each image.

See [Choosing settings](customization.md) for private and community setups, sign-up options, branding, calls and Element Web preferences.

## Environment variables

See the [optional infrastructure reference](infrastructure.md) and the [0.5.0 operator guide](0.5.0.md) for selectors, private credential files and migration constraints. The defaults retain the current database, media and TURN behavior. The optional switches also appear in the Compose examples and Unraid templates.

### Monitoring and maintenance on both images

| Variable | Default | Purpose |
|---|---|---|
| `MATRIX_METRICS` | `false` | Enable dedicated [Prometheus endpoints](maintenance.md#private-monitoring) on a trusted network. |
| `MATRIX_BACKUP_TIME` | Empty | Daily UTC time in HH:MM. Requires a separate private /backup mount. |
| `MATRIX_PENDING_LIMIT` | `0` | Stop rotation at 1–365 pending uploads. Zero keeps unlimited pending copies. See [backup health](maintenance.md#backup-health). |
| `MATRIX_BACKUP_KEEP` | `7` | Keep 1–365 [rotating backups](maintenance.md#scheduled-backups) per role. |

### Compose settings for both images

Each project reads its own `.env`. These settings control Docker Compose.

| Variable | Default | Purpose |
|---|---|---|
| `MATRIX_IMAGE` | Matching GHCR image tagged `0.5.0` | Select the same release for both projects. |
| `MATRIX_DATA_PATH` | `./data` | Host directory mounted at `/data`. Give each container a separate directory. |
| `MATRIX_HTTP_BIND` | `127.0.0.1` | Bind to a trusted LAN address for a proxy on another host. |
| `MATRIX_HTTP_PORT` | `8080` | Host port mapped to container port 8080. Choose distinct ports when sharing a host and bind address. |

After changing `.env`, run `docker compose up -d` in the affected project directory. For edits to existing YAML overrides, restart the container.

### matrix-suite

| Variable | Required | Description |
|---|---|---|
| `MATRIX_SERVER_NAME` | Yes | Domain in Matrix IDs, such as `chat.example.org` for `@alice:chat.example.org`. Fixed after the first start. |
| `MATRIX_QR_LOGIN` | No | `inherit` (default), `true` or `false` for Synapse MSC4108 QR rendezvous. Check device login policy separately. OIDC fresh login does not cover every device flow. |
| `MATRIX_FEDERATION` | No | `inherit` (default) or `true` leaves Synapse defaults in place. `false` supplies an empty federation domain whitelist. This does not close network routes. |
| `MATRIX_ADMIN_USERNAME` | No | Optional [initial local administrator](operations.md#administrators) for a new database. Leave empty when using OIDC only. |
| `MATRIX_WEB_CLIENT` | No | [Web client](#web-client) at `/`. Defaults to `element`, also accepts `sable` from 0.2.7. |
| `MATRIX_ADMIN_UI` | No | [Administration interface](#administration-interface) at `/admin/`. Defaults to `ketesa` and also accepts `element` or `none`. Release 0.2.5 ignores this setting. |
| `MATRIX_PUBLIC_URL` | Yes | HTTPS origin that the reverse proxy serves, such as `https://chat.example.org`. No path. |
| `MATRIX_RTC_URL` | No | HTTPS origin of matrix-rtc, such as `https://rtc.example.org`. It must use a different hostname or port from `MATRIX_PUBLIC_URL`. Leave empty to run without calls. |
| `MATRIX_RTC_INTERNAL_URL` | No | Direct address Synapse uses for matrix-rtc, such as `http://matrix-rtc:8080` on a shared Docker network. Defaults to `MATRIX_RTC_URL`. |
| `MATRIX_PROXY_CIDR` | No | Address or network of the reverse proxy, trusted for the client address in `X-Forwarded-For`. See [Reverse proxy address](#reverse-proxy-address). |
| `PUID`, `PGID` | No | Owner and group of the editable files in `/data/config`. Set both or neither. |
| `MATRIX_TURN_HOST` | No | coturn host for Element's legacy one-to-one calls. Needs `/data/secrets/turn`. |
| `MATRIX_TURN_UDP_PORT`, `MATRIX_TURN_TLS_PORT` | With TURN | coturn's UDP and TLS ports. Set at least one. |
| `MATRIX_OIDC_ISSUER` | No | Leave empty for local accounts. For optional single sign-on, use the exact issuer URL from your OpenID Connect provider. |
| `MATRIX_OIDC_CLIENT_ID` | With OIDC | Client ID at the provider. |
| `MATRIX_OIDC_CLIENT_SECRET` | With OIDC, unless `/data/secrets/oidc` exists | Client secret at the provider. Takes precedence over `/data/secrets/oidc`. Only MAS receives it: the services do not inherit the variable. |
| `MATRIX_OIDC_NAME` | No | Name on the sign-in button. Defaults to `Single sign-on` when unset or blank. |
| `MATRIX_OIDC_FORCE_REAUTH` | No | Set to `true` to require a fresh upstream transaction for each OAuth or compatibility SSO approval. Defaults to `false`. Requires the PENALTE MAS build. |
| `MATRIX_OIDC_BACKCHANNEL_LOGOUT` | No | How MAS handles signed provider logout notifications. Choose `do_nothing` (default), `logout_browser_only`, or `logout_all`. |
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
| `branding/` | matrix-suite only. Logos, images and pages for Element Web, served at `/branding/` | You |
| `config-admin/` | Native nginx and supervisord overrides, root only | Administrators |
| `config-effective/` | Redacted previews of the generated configuration, refreshed on each start | Read only |
| `secrets/` | Generated and supplied secrets, root only | Rarely, as root |

matrix-suite also keeps PostgreSQL, Synapse's media and signing key, and the initialized server name under `/data`.

## Editable overrides

Matrix Suite creates each missing override file from its commented [example](examples/) when the corresponding component first runs. For example, selecting Sable creates `config/sable.yaml`. All settings start commented out, so the generated defaults still apply. Existing files, including older files containing only `{}`, stay untouched. Remove the empty `{}` before adding YAML keys to an older file. Matrix RTC still creates minimal overrides.

The [examples](examples/) list options, upstream defaults and settings the image manages. Copy only the entries you need into your existing file and remove one leading `#` from each selected line, including parent keys. Replace placeholders before restarting. The examples include alternatives that cannot run together. Copying a fully commented file over an existing override resets your changes.

| File in `config/` | Image | Applies to | Every setting |
|---|---|---|---|
| `synapse.yaml` | matrix-suite | Synapse | [example](examples/synapse.yaml) |
| `mas.yaml` | matrix-suite | Matrix Authentication Service | [example](examples/mas.yaml) |
| `rtc-registration.yaml` | matrix-suite | Synapse's registration of matrix-rtc, created when `MATRIX_RTC_URL` is set | [example](examples/rtc-registration.yaml) |
| `sable.yaml` | matrix-suite | Sable’s public `config.json` | [example](examples/sable.yaml) |
| `element-web.yaml` | matrix-suite | Element Web's public `config.json` | [example](examples/element-web.yaml) |
| `ketesa.yaml` | matrix-suite | Ketesa public settings and branding | [example](examples/ketesa.yaml) |
| `element-admin.yaml` | matrix-suite | Element Admin's public settings | [example](examples/element-admin.yaml) |
| `postgresql.conf` | matrix-suite | PostgreSQL, included by its native configuration | [example](examples/postgresql.conf) |
| `livekit.yaml` | matrix-rtc | LiveKit | [example](examples/livekit.yaml) |
| `rtc-auth.yaml` | matrix-rtc | lk-jwt-service environment variables, as string values | [example](examples/rtc-auth.yaml) |

Nested mappings merge recursively. Lists replace the default as a whole, except lists whose default items have an `id`, such as MAS's `upstream_oauth2.providers`: an item with the same `id` merges into the default item, and any other item is added. For example, to make Element Web default to the dark theme, put this in `element-web.yaml`:

```yaml
default_theme: dark
```

### Which settings are locked?

The images generate defaults and merge your overrides. A **locked** value must match the generated value or startup stops. Only selected components load their overrides. Removing a conflicting key restores the generated value on the next start. A setting omitted from an example may still be technically editable.

| File | What the stack enforces | What remains editable |
|---|---|---|
| `sable.yaml` | `homeserverList` contains only `MATRIX_SERVER_NAME`. `defaultHomeserver` is the integer `0`. | `allowCustomHomeservers`, `disableAccountSwitcher`, branding, initial and locked user preferences |
| `element-web.yaml` | `default_server_config.m.homeserver` uses `MATRIX_PUBLIC_URL` and `MATRIX_SERVER_NAME`. Alternate server selectors are rejected. | Other discovery entries, `disable_custom_urls`, `disable_guests`, branding and preferences |
| `element-admin.yaml` | `serverName` equals `MATRIX_SERVER_NAME`. | Optional `synapseApiRoot`, `masApiRoot` and `lockedDown`. Use both public API roots for locked-down mode. The app setting does not configure nginx headers. |
| `ketesa.yaml` | `restrictBaseUrl` equals `MATRIX_PUBLIC_URL` and `wellKnownDiscovery` is false. Hosted `etkeccAdmin` is excluded. | Local instance, branding, menu and `corsCredentials` set to `same-origin` or `omit` |
| `synapse.yaml` | `server_name` matches the initialized server name. | The loader also accepts changes to the public URL, listeners, database, MAS connection and RTC registration list. Preserve these connections. |
| `mas.yaml` | `matrix.homeserver` matches the initialized server name. Explicit [OIDC session policies](#sign-in) must agree with the generated provider. Disabling passwords requires an enabled provider. | Branding, templates, claims, additional providers and account policies. The loader also accepts changes to backend endpoints and credentials. |
| `rtc-registration.yaml` | `as_token` and `hs_token` must match `secrets/rtc-as` and `secrets/rtc-hs`. | Namespaces and rate limits. Changing proxy routing or scopes can break calls. |
| `postgresql.conf` | The bundled startup commands set loopback listening and the Unix socket directory. PostgreSQL reads this file directly. | Tuning settings. Changing the port or data paths can break startup. |
| `livekit.yaml` | The RTC image checks that the initialized API secret still exists. It does not lock the merged LiveKit settings. | Media tuning. Keep the generated ports, keys, webhook and `room.auto_create` so they agree with the authorizer. |
| `rtc-auth.yaml` | Keys must be valid environment variable names and values must be strings. The image requires both registration tokens. | Logging, Redis and federation options. The loader also accepts changes to service URLs, credentials and the homeserver name. |

Keep the generated backend connections unless you manage all dependent services. Explicit synapse.yaml settings win over QR and federation selectors. Review config-effective after changing them. Suite adds the RTC registration and [bridge files](operations.md#bridges) to any manual application service list. Service-specific validation can still reject settings accepted by the override loader.

### Native overrides

For nginx and supervisord, put a file in `config-admin/`. Make it root-owned with mode `0644` or stricter, starting from the matching preview in `config-effective/` except for `nginx.conf`.

- `nginx-extra.conf` adds directives to the server block, such as `client_max_body_size` or `proxy_read_timeout`.
- For a full nginx replacement, copy `config-effective/nginx.conf.template` to `config-admin/nginx.conf`. Keep the active `@SCHEME@` placeholders and, on matrix-suite, `@TRUST@`. Release 0.2.6 also requires `@ADMIN_UI@`. Keep both occurrences of `@WEB_CLIENT@` for client switching. The rendered preview already contains resolved addresses and cannot track future environment changes.
- `supervisord.conf` replaces the bundled file.

### Previews

On each start, both images write the generated configuration to `config-effective/`. Private YAML previews require root access (0600). Known credential fields and database URLs are masked. Use `!secret` for custom settings and review files before sharing them.

## Secrets

`/data/secrets/` is owned by root with mode `0700`. Create any file you supply as root with mode `0600`.

| File | Image | Source |
|---|---|---|
| `synapse-db`, `synapse-macaroon`, `mas-db`, `synapse-mas`, `mas-encryption`, `mas-rsa.pem` | matrix-suite | Generated on first start |
| `rtc-as`, `rtc-hs` | matrix-suite | Generated on the first start with `MATRIX_RTC_URL` set |
| `rtc-as`, `rtc-hs` | matrix-rtc | Copied from matrix-suite. See [Deployment](deployment.md#3-copy-the-call-tokens) |
| `livekit-api` | matrix-rtc | Generated on first start |
| `turn` | Either | You supply coturn's shared secret |
| `oidc` | matrix-suite | You supply the OIDC client secret, unless you set `MATRIX_OIDC_CLIENT_SECRET` |

### Secrets in overrides

To use a private value in a YAML override, put it in `/data/secrets/overrides/<file>/`, where `<file>` is the override's name without `.yaml`. Then refer to it with `!secret`. For example, store Synapse's SMTP password in `/data/secrets/overrides/synapse/smtp-pass` and add to `config/synapse.yaml`:

```yaml
email:
  smtp_pass: !secret smtp-pass
```

The preview shows a redacted reference. `element-web.yaml`, `sable.yaml`, `ketesa.yaml` and `element-admin.yaml` cannot use secrets, because browsers download those settings.

## File ownership

`PUID` and `PGID` set the owner of `config/`, `branding/` and the editable files in `config/`, with group-writable modes. Unraid uses `99` and `100`. They change file ownership only: each service still runs under its own account, and databases, media, keys, secrets and `config-admin/` keep their own owners. Avoid recursive permission changes on the data directory.

## Web client

Set `MATRIX_WEB_CLIENT=element` (default) or `MATRIX_WEB_CLIENT=sable` and recreate matrix-suite. One client serves `/` and `/config.json` at a time. This choice is independent of the admin UI and installed mobile apps. Versions through 0.2.6 only serve Element.

Before switching, check your recovery key and encrypted message backup. Sign out of the old web client and close its tabs. Expect to sign in and verify the new browser session. Switch back by restoring the previous setting and recreating the container. Both clients keep their own override files. Only the active one is loaded.

Sable uses `MATRIX_SERVER_NAME` for HTTPS Matrix discovery. Serve `/.well-known/matrix/client` on that domain even if the public URL uses a different host or port. The default login screen offers just that server. This is a client preference, not a server access policy.

After starting Sable, edit [`config/sable.yaml`](examples/sable.yaml). For example, to suggest Portuguese for new users, uncomment the following two lines under initial preferences and change the language value. Leave the separate `settingsLocked` section commented so users can choose another language.

```yaml
settingsDefaults:
  language: pt
```

Restart matrix-suite and check `config-effective/sable.yaml` or `/config.json` for the result. Element themes and branding settings do not transfer. The suite supplies a minimal configuration without the [upstream sample service endpoints](https://docs.sable.moe/installation/self-hosting/). Review optional services such as push notifications before configuring them. The bundled schema is available at `/config.schema.json`.

If you maintain a full nginx override, merge the web include and config alias from `config-effective/nginx.conf.template` before selecting Sable. Existing Element-only templates can keep running with the default.

## Administration interface

This selector is available from 0.2.6. Release `0.2.5` always serves Element Admin. See the [upgrade instructions](upgrading.md) for existing nginx overrides.

Open `/admin/` on `MATRIX_PUBLIC_URL`. Recreate the container after changing `MATRIX_ADMIN_UI`. Existing deployments also switch to Ketesa on upgrade unless you set `element` first. If you have replaced nginx.conf, update it from the new template to include the admin selector.

| Value | Result |
| --- | --- |
| `ketesa` | Ketesa with MAS sign-in. Edit [ketesa.yaml](examples/ketesa.yaml) for branding, sidebar links and account protection. |
| `element` | Element Admin with its existing `element-admin.yaml`. |
| `none` | Both `/admin` and `/admin/` and all their subpaths return 404. |

Only the active frontend reads its settings. Switching preserves both override files. Sign out before switching to clear the old session. Switching or disabling the frontend leaves sessions and administration APIs active. [Restrict administrative routes at the reverse proxy](deployment.md) if needed.

Ketesa uses `MATRIX_PUBLIC_URL` even when Matrix IDs use a delegated domain. The suite locks `restrictBaseUrl`, disables discovery overrides and limits browser API connections to the same origin. It uses local `instance` settings instead of the hosted `etkeccAdmin` service. Hosting controls for support, payments, actions, monitoring and notifications are unavailable. The upstream cookie option `include` is excluded. Theme and language remain browser preferences.

Ketesa uses a separate storage prefix to keep its logout from clearing Element Web data. Both apps still share an origin, so a script vulnerability in one could expose the other's data. The frontend restrictions do not grant or enforce server permissions.

## Sign-in

### Local accounts

Local username and password sign-in works by default in both Element and Sable. Leave the OIDC settings empty. The bundled Matrix Authentication Service (MAS) handles local passwords. A client can open the MAS sign-in page without using an external identity provider.

Password registration is off by default. An enabled OpenID Connect provider can still create accounts on first sign-in. Create local accounts with MAS, adding `--admin` for an administrator:

```sh
docker exec -it matrix-suite mas-cli manage register-user --config /run/matrix-suite/mas.json
```

### Optional OpenID Connect

Adding an external provider keeps local password login enabled. Set `MATRIX_OIDC_NAME` to the label you want on the button. To use only single sign-on, [disable passwords](#changing-how-sign-in-works) after you have verified access through the provider.

1. In the provider, create a confidential client with the callback `https://chat.example.org/auth/upstream/callback/01KF5QNHKZBS6DVJN4WQMX68AG`, using your public URL. It needs the `openid`, `profile` and `email` scopes.
2. Set `MATRIX_OIDC_ISSUER` to the provider's exact issuer URL, and `MATRIX_OIDC_CLIENT_ID` and `MATRIX_OIDC_CLIENT_SECRET` to the client's ID and secret. Recreate matrix-suite.

Docker stores `MATRIX_OIDC_CLIENT_SECRET` in the container settings and Unraid saves it in the template on the flash drive. To store it only in the data directory, leave the variable empty and put the secret in `/data/secrets/oidc` as root.

By default, the first provider sign-in creates a Matrix account without confirmation. Matrix Suite lowercases `preferred_username` for new Matrix IDs and preserves display name capitalization. Ensure usernames are unique after lowercasing and contain only valid Matrix ID characters. Check that the provider supplies `preferred_username`, `name` and `email` for the username, display name and email address.

### Fresh sign-in and logout

Signing out of a client ends that client session. MAS can retain a browser session. If you also use an external provider, its browser session may sign you back in. The two optional policies below work independently from 0.2.6 onward.

If you use an external provider on a shared browser, you can set these values in matrix-suite's `.env` or [Unraid variables](unraid.md#fresh-sign-in-and-provider-logout) and recreate matrix-suite after configuring the provider.

```dotenv
MATRIX_OIDC_FORCE_REAUTH=true
MATRIX_OIDC_BACKCHANNEL_LOGOUT=logout_browser_only
```

- **Fresh sign-in** — Configure reauthentication for your OIDC client if the provider supports it. The [PENALTE MAS fork](https://github.com/penalte/matrix-authentication-service) sends [`prompt=login`](https://openid.net/specs/openid-connect-core-1_0.html#AuthRequest) for each new OAuth or compatibility SSO approval. The provider controls the authentication challenge. Complete approval within ten minutes. A second login in another tab supersedes the first. Existing client sessions, refresh tokens, device codes and direct password login are outside this policy.
- **Provider logout** — Register `https://chat.example.org/auth/upstream/backchannel-logout/01KF5QNHKZBS6DVJN4WQMX68AG` as the client's [back-channel logout URL](https://openid.net/specs/openid-connect-backchannel-1_0.html), using your public host. Keep the sign-in callback above. A signed notification from the provider ends matching MAS browser sessions with `logout_browser_only`. Choose `logout_all` only if you also want to end associated client sessions. Signing out of Element alone does not trigger this provider notification.

These settings require the generated provider to be enabled. Startup rejects conflicting overrides in `config/mas.yaml`. The defaults `false` and `do_nothing` leave explicit YAML settings in place. To revert, also check `account.reauthentication_provider` and the provider's `on_backchannel_logout`.

### Verify the session policies

1. Check `docker exec matrix-suite mas-cli --version` and review `config-effective/mas.yaml` privately. With both settings above, expect `account.reauthentication_provider` to match the provider ID in the callback and `on_backchannel_logout` to be `logout_browser_only`.
2. Sign in to Element Web, then sign out of Element only. Keep the same browser profile and cookies. Start sign-in again and cancel the provider challenge. Confirm Element stays signed out. Repeat and complete the challenge. Test compatibility SSO separately if used.
3. Sign out at the external provider and confirm MAS logs show a matching browser session ended. With browser-only logout, verify an already signed-in mobile client can still refresh.

### Changing how sign-in works

Change sign-in in `mas.yaml`; [`config-effective/mas.yaml`](#previews) shows the current settings. Before disabling passwords, verify administrator access through OIDC in a separate browser. Keep a backup and host access to restore the file and restart matrix-suite if the provider fails. With a single enabled provider, hide the password form using this override.

```yaml
passwords:
  enabled: false
```

Then the provider is the only way in: accounts that have only a password can no longer sign in, and nobody can sign in while the provider is down. matrix-suite refuses this setting when no provider is set.

To change the provider's settings, name it by its `id` and give only what changes. For example, to show the confirmation screen again and let people pick their own username:

```yaml
upstream_oauth2:
  providers:
    - id: 01KF5QNHKZBS6DVJN4WQMX68AG
      claims_imports:
        skip_confirmation: false
        localpart:
          action: suggest
```

The other import actions are `ignore`, `force` and `require`; see MAS's [claims imports](https://element-hq.github.io/matrix-authentication-service/reference/configuration.html#upstream_oauth2). Skipping the screen needs `localpart` set to `require` and no `suggest` action.

## Customizing Element Web

Element Web reads its settings from `/config.json`, which matrix-suite generates from `config/element-web.yaml`. Your customizations live in the data directory, not in the image, so they carry over to new releases.

1. Add the [Element Web options](https://github.com/element-hq/element-web/blob/v1.12.38/docs/config.md) you want to `config/element-web.yaml`.
2. Restart the container.
3. Check the result at `https://chat.example.org/config.json`, or in `config-effective/element-web.yaml`.

Matrix Suite fixes the default homeserver. By default, `disable_custom_urls` and `disable_guests` are true. Both can be changed independently. Every browser downloads these settings, so never put private values in this file.

| To change | Options |
|---|---|
| Name and theme | `brand`, `default_theme`, and colors and fonts with [`setting_defaults.custom_themes`](https://github.com/element-hq/element-web/blob/v1.12.38/docs/theming.md#custom-themes) |
| Sign-in pages | A logo and background in [`branding/`](#your-own-logo-images-and-pages), `branding.auth_footer_links`, `embedded_pages.login_for_welcome` |
| Welcome and home pages | `welcome.html` and `home.html` in [`branding/`](#your-own-logo-images-and-pages), or `embedded_pages.welcome_url` and `embedded_pages.home_url` |
| Sign-in flow | `sso_redirect_options`, such as `immediate: true` to open the sign-in page directly, and `logout_redirect_url` |
| Visible features | `UIFeature.*` flags under `setting_defaults`, such as `UIFeature.feedback` or `UIFeature.locationSharing`, and labs flags under `features` |
| User defaults | Other settings under `setting_defaults`, such as `MessageComposerInput.showPollsButton` |
| Calls | `element_call.use_exclusively: true` keeps only Element Call, which uses matrix-rtc, and removes the Jitsi option |
| Integration manager | `integrations_ui_url`, `integrations_rest_url` and `integrations_widgets_urls` set to `null` turn off Element's hosted integration manager |
| Policies and help | `terms_and_conditions_links`, `report_event.admin_message_md`, `help_url`, `user_notice` |

For example:

```yaml
brand: Example Chat
default_theme: dark
branding:
  auth_footer_links:
    - text: Code of conduct
      url: https://example.org/conduct
element_call:
  use_exclusively: true
integrations_ui_url: null
integrations_rest_url: null
integrations_widgets_urls: null
setting_defaults:
  UIFeature.feedback: false
```

### Your own logo, images and pages

matrix-suite creates a `branding/` folder in the data directory and serves everything in it at `https://chat.example.org/branding/`. Copy your files there; on Unraid, that is `appdata/matrix-suite/branding/` on the appdata share.

Element Web uses these file names automatically after a restart:

| File | Used as |
|---|---|
| `logo.svg`, `logo.png` or `logo.webp` | Logo on the sign-in pages |
| `background.jpg`, `background.jpeg`, `background.png` or `background.webp` | Background of the sign-in pages |
| `welcome.html` | Welcome page, instead of Element's own |
| `home.html` | Home page inside the app ([guide](https://github.com/element-hq/element-web/blob/v1.12.38/docs/custom-home.md)) |

Refer to any other file as `/branding/<file>`, for example in `branding.auth_footer_links` or `custom_translations_url`. Settings in `element-web.yaml` take precedence over the automatic ones, and `embedded_pages.login_for_welcome: true` replaces any welcome page with the sign-in form.

Everything in `branding/` is public. Files must be readable by all users, and symbolic links are not served.

The browser tab icon, the image shown in link previews and Element's built-in text come from Element's build. Configuration cannot change them, except text through `custom_translations_url`.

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
