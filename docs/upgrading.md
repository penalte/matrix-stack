# Upgrading

## Updating an existing installation

Record both image versions and save the current settings privately. Stop both containers for a consistent backup of both complete data directories, including hidden files. Keep the same data paths and server name. Read the applicable version notes below in order from your installed version to your target.

- **Compose** — Set `MATRIX_IMAGE` in each project's existing `.env` to the corresponding image with the same release tag. In each project directory run `docker compose pull` followed by `docker compose up -d`. Start matrix-suite first. A restart alone reuses the previous image and environment.
- **Unraid** — Use **Edit** to update **Repository** for each container and click **Apply**. If tracking `latest`, pull the updated images through Docker Manager. Preserve the saved templates and appdata paths.

Check both containers are healthy and [verify chat and calls](deployment.md#7-verify). If a migration prevents using the previous version, restore the matching pre-upgrade data and settings before starting the previous images. Restoring a backup loses changes made since the backup.

## 0.4.2 to 0.5.0

Keep both data directories, private settings and templates. No new services or switches are required. Before stopping anything, [check both candidates and confirm calls are idle](0.5.0.md#before-maintenance). Older RTC images need a manual call check. Review the rendered listener differences, any changed upstream MAS templates and the generated nginx preview alongside private overrides. Keep the existing authentication policy. An invalid scheduled backup pointer now fails the check even if a different copy is usable.

Rehearse recovery with the original images. After the change, check chat, local login, your provider if configured, client consent, browser logout, admin access and an actual call before enabling any [optional features](0.5.0.md). For older installations also read the intervening sections below.

## 0.4.1 to 0.4.2

Keep the existing mounts, secrets, overrides, MAS templates and network settings. Run [preflight](maintenance.md#check-an-upgrade) on both hosts with each existing backup mount attached. Resolve any [pending uploads](maintenance.md#retry-an-older-upload) with the matching original image before switching versions. Older manifests without a size field remain readable. Deep verification requires the version that created the archive.

Existing Suite deployments already use MAS. Skip the standalone Synapse importer. For 0.2.8, rehearse the [cold backup recovery](#recover-a-028-cold-backup) first.

## 0.4.0 to 0.4.1

Record the current digest and configuration of each role. Pin matching versions in both host definitions. Run the [offline checks](maintenance.md#check-an-upgrade) before switching. Finish pending uploads with the original version. Keep the existing identity, OIDC provider ID, MAS template tree, nginx overrides, relay, database and media settings. With external databases, confirm the expected endpoint before the first start records database identifiers. Do not combine a version change with a storage migration.

A new setup writes a private .suite-bootstrap marker before saving its identity. If the first database connection fails, correct the service or credentials and retry with the same name and database. Do not create this marker manually, delete initialized markers or force recovery over a partial PostgreSQL cluster. Use the original backup if an established server is missing files.

## Recover a 0.2.8 cold backup

Version 0.2.8 predates matrixctl. Keep the original digests, environment, Unraid or Compose definitions and network settings separately. Check for active calls. During an approved maintenance window stop both roles cleanly and confirm both are stopped. On each host take a fresh archive of the **contents** of the whole data mount with numeric ownership, including hidden files. Use a fresh private destination outside the source.

```sh
umask 077
mkdir /srv/matrix-cold
tar --numeric-owner -C /srv/matrix-data -cf /srv/matrix-cold/data.tar .
(cd /srv/matrix-cold && sha256sum data.tar > SHA256SUMS)
```

Use a dedicated directory for each role. Verify the checksum against an independently protected record and keep an encrypted off-host copy. Never use an archive from an untrusted source. Only plain regular files and directories are supported. Stage the archive on a Linux Docker host in a **new empty** directory. Run from the repository root, substituting matrix-rtc and the corresponding paths on the call host.

```sh
role=matrix-suite
mkdir -m 700 /srv/matrix-stage
docker run --rm -i --network none --entrypoint python3 \
  -v /srv/matrix-cold:/legacy:ro -v /srv/matrix-stage:/data \
  "ghcr.io/penalte/$role:0.5.0" - "$role" < deploy/stage-legacy.py
```

The helper verifies the data.tar checksum, role files and basic cluster layout. It never switches the running container. Rehearse starting the staged data with the original images on a network isolated from production, and verify both services. Keep the untouched archive. Use the candidate on copies with original settings and compare templates, branding, custom routes, login, existing sessions, attachments and both token paths. A direct upgrade is supported without deploying intermediate versions. Review each intervening section below. For rollback stop both roles and stage fresh copies from before the change with the saved images and settings. Never run two connected copies of a production identity.

## 0.3.1 to 0.4.0

Keep both data paths, the existing relay and all authentication settings. The default stack still uses bundled PostgreSQL, local media, unchanged login policies and no offsite uploads. None of the new infrastructure selectors are required. Follow the [optional infrastructure guide](infrastructure.md) for separate changes after verifying the upgrade.

Capture existing backups and [stage a rollback point](infrastructure.md#stage-a-rollback) before upgrading. Run preflight on both hosts and check active calls. Preserve any custom MAS templates and existing Sable and Ketesa settings. Check old sessions, sign-in, media, branding and a real call before retiring backups. Use a portable export for database or architecture migrations. Physical backups require the matching database version and architecture.

## 0.3.0 to 0.3.1

Keep the existing server name, service choices, volumes and environment. Back up both hosts. Run the [candidate preflight](maintenance.md#check-an-upgrade) before changing the deployed images. Compare custom MAS templates with the upstream files when flagged. A successful render checks syntax and sample contexts. Test an actual sign-in after upgrade.

Monitoring and automatic backups default to off. No new public ports, login policies or database migrations are required by the wrapper. Keep the 0.3.0 image and backup until sessions, discovery, branding, both RTC token paths and a real call have been checked.

## 0.2.8 to 0.3.0

Keep your existing environment and volumes. Both image tags move together. No component version, database major, selected web client, authentication fork or OIDC default changes. QR and federation selectors default to inherit. Explicit Synapse settings win. Custom log_config remains supported. The default logging configuration reduces routine HTTP access and resource registration messages.

Inspect /data/appservices before upgrading. Suite makes that directory root-only and loads every *.yaml registration there. Remove stale copies or duplicate registrations before starting. Manual lists keep the required RTC registration. Existing accounts are unchanged. Leave MATRIX_ADMIN_USERNAME unset for upgrades.

Check both services with [matrixctl doctor](operations.md), verify the selected web and admin clients, branding, an existing session, login, calls and application services. Keep your stopped backup until verified.

## 0.2.7 to 0.2.8

Upgrade both images together. Back up both data directories and keep the previous image digests. The update retains existing configuration files and does not change the default client, admin interface or OIDC session policy.

- MAS 1.31.1 requires same-origin JSON POST requests for browser-session GraphQL operations. Check custom logout pages through the public HTTPS proxy. Preserve the browser's fetch metadata headers. If you maintain a copy of MAS templates, compare it with the updated image before switching versions.
- The default OIDC username mapping now lowercases new Matrix IDs. Check whether provider usernames differ only in case. Existing IDs and explicit mapping templates are unchanged.
- Reload web clients after the upgrade. Check the configured homeserver, sign-in, session refresh, administration and a call before retiring backups. Compare persistent overrides with the [updated examples](examples/) to see new options.

## 0.2.6 to 0.2.7

Review the [locked settings](configuration.md#which-settings-are-locked) before upgrading or switching frontends. Existing overrides are preserved. A conflicting value stops startup and the error identifies the affected setting.

- In `element-web.yaml`, remove conflicting `m.homeserver` entries under `default_server_config`. Remove `default_server_name`, `default_hs_url`, `fallback_hs_url` and their camelCase equivalents. Use the canonical `default_server_config` spelling for other discovery entries.
- In `element-admin.yaml`, remove any conflicting `serverName`. In `sable.yaml`, leave `homeserverList` and `defaultHomeserver` to the stack.
- The optional OIDC button now defaults to `Single sign-on`. Set `MATRIX_OIDC_NAME` to preserve a custom label. Existing explicit names still apply.
- If MAS passwords are off, verify that at least one OIDC provider is enabled. Test sign-in before closing the current session.

## 0.2.5 to 0.2.6

Release 0.2.6 defaults to Ketesa at `/admin/`. To keep Element Admin, set `MATRIX_ADMIN_UI=element` before recreating matrix-suite. Use `none` to disable the frontend. Sign out of the old interface first. Both configuration files survive a switch.

If you maintain a full `config-admin/nginx.conf` override, replace the old hardcoded admin locations with this line inside the server block.

```nginx
include /opt/matrix-suite/admin-@ADMIN_UI@.conf;
```

Keep the existing `@SCHEME@` and `@TRUST@` placeholders. Startup rejects an override missing the selector and writes the new template to `config-effective/nginx.conf.template`. An override of `nginx-extra.conf` alone needs no change.

After startup, check [the selected interface](configuration.md#administration-interface) through your public HTTPS address. Confirm that sign-in works or, with `none`, that `/admin/` returns 404.

## 0.2.4 to 0.2.5

Back up both data directories and upgrade both images to `0.2.5`. Sign-in
behavior is unchanged unless you enable the [OIDC session policies](configuration.md#optional-openid-connect).
Verify your provider requires a credential challenge before enabling fresh
authentication. To roll back, remove `account.reauthentication_provider` from
`mas.yaml` if you added it and unset `MATRIX_OIDC_FORCE_REAUTH` before
restoring the previous images.

## 0.2.3 to 0.2.4

Back up both complete data directories, including hidden files. Upgrade older installations through 0.2.3 first so all required secrets exist. Startup stops if an existing installation lacks its identity, database control files, signing key or required generated secrets. Restore a matching backup if a file is missing. A completely empty volume still starts a fresh installation.

If you replaced `config-admin/nginx.conf`, reapply your changes to the new [nginx template](configuration.md#native-overrides). The template is written even when startup rejects an old override. Extra directives in `nginx-extra.conf` need no changes.

Set both images to `0.2.4` and recreate them. Private YAML previews now require root access. For [token rotation](deployment.md#rotate-the-tokens), replace both tokens explicitly.

## 0.2.2 to 0.2.3

Set both images to `0.2.3` and recreate them. No settings change.

With single sign-on, the first sign-in of a new account no longer shows MAS's confirmation screen: the account takes the provider's username, display name and email address. To keep the screen, add the example in [Changing how sign-in works](configuration.md#changing-how-sign-in-works) to `mas.yaml`.

A `mas.yaml` that lists the provider with id `01KF5QNHKZBS6DVJN4WQMX68AG` now changes the generated provider instead of replacing the whole list. If yours repeats every setting, it still works; you can cut it down to the settings you change. Check the result in `config-effective/mas.yaml`.

On Unraid, the templates are now named `my-matrix-suite.xml` and `my-matrix-rtc.xml`. An existing container needs nothing: set **Repository** to the new tag in **Edit**. If `templates-user` also holds a copy such as `matrix-suite.xml`, remove it, as [Add the templates](unraid.md#add-the-templates) explains.

## 0.2.1 to 0.2.2

Set both images to `0.2.2` and recreate them. No settings change.

matrix-suite gains `MATRIX_OIDC_CLIENT_SECRET` for the single sign-on client secret. An existing `/data/secrets/oidc` keeps working. On Unraid, add it to the existing container: in **Edit**, choose **Add another Path, Port, Variable**, then **Variable**, set the key to `MATRIX_OIDC_CLIENT_SECRET` and turn on **Password Mask**.

## 0.2.0 to 0.2.1

Set both images to `0.2.1` and recreate them. No settings change.

On its first start, matrix-suite creates the `branding/` folder for [Element Web customization](configuration.md#your-own-logo-images-and-pages) and a new Synapse secret, `secrets/synapse-macaroon`. Sessions carry over.

An installation that still runs a development build from before 0.1.0 must start 0.2.0 once before 0.2.1.

## 0.1.0 to 0.2.0

In 0.2.0, calls move out of matrix-suite into the new matrix-rtc image, which can run on another host. Chat data, accounts and sessions carry over unchanged. Calls stop until matrix-rtc is running, and calls in progress during the upgrade end. Complete the intermediate upgrades above before installing 0.2.4.

### 1. Prepare

1. Choose where matrix-rtc runs: a host with a public IP, such as a VPS, or the current host with the media ports forwarded.
2. Create a DNS record for its own hostname, such as `rtc.example.org`. See [Deployment](deployment.md#1-dns).
3. Stop matrix-suite and back up its data directory.

### 2. Update matrix-suite

**Unraid.** Edit the container:

- set **Repository** to `ghcr.io/penalte/matrix-suite:0.2.3`;
- remove the `30001/tcp` and `30002/udp` port mappings and the **LiveKit advertised IP** variable (`MATRIX_RTC_NODE_IP`);
- add the variable `MATRIX_RTC_URL` with your call hostname, such as `https://rtc.example.org`.

Keep your saved template. Use the [current template](../templates/my-matrix-suite.xml) as a reference for missing fields.

**Compose.** The Compose file moved to `deploy/matrix-suite/` and now runs the published release by default:

1. Stop the old project from the repository root with `docker compose down`.
2. Copy your `.env` to `deploy/matrix-suite/.env` and compare it with the new [`.env.example`](../deploy/matrix-suite/.env.example).
3. Set `MATRIX_DATA_PATH` to your existing data directory, such as `../../data`, and `MATRIX_IMAGE` to `ghcr.io/penalte/matrix-suite:0.2.3` or a local build.
4. Add `MATRIX_RTC_URL` and remove `MATRIX_RTC_NODE_IP`.
5. Start it from `deploy/matrix-suite/` with `docker compose up -d`. The container is now named `matrix-suite`.

On its first start, matrix-suite warns about settings that moved:

| Warning about | What to do |
|---|---|
| `MATRIX_RTC_NODE_IP` | Set it on matrix-rtc instead, if you need it |
| `config/livekit.yaml`, `config/rtc-auth.yaml` | Move any changes you made to the same files on matrix-rtc |

After matrix-rtc works, you can delete those two files and `secrets/livekit-api` from matrix-suite. matrix-rtc generates its own LiveKit secret.

### 3. Install matrix-rtc

For this intermediate step set the call image to `ghcr.io/penalte/matrix-rtc:0.2.3` before starting it. The current templates default to a later release.

matrix-suite keeps its existing `rtc-as` and `rtc-hs` tokens. Copy them to matrix-rtc and start it as described in [Deployment](deployment.md#3-copy-the-call-tokens), or on Unraid in [Install matrix-rtc on Unraid](unraid.md#install-matrix-rtc-on-unraid).

### 4. Update the reverse proxy and firewall

- The chat hostname no longer serves `/livekit/`. Its proxy needs no other change.
- Add a proxy host for the call hostname, with WebSockets enabled.
- Forward or open `30001/tcp` and `30002/udp` to the host that runs matrix-rtc, and close them on the old host if it no longer runs it.

### 5. Verify

Follow [Verify](deployment.md#7-verify). Clients pick up the new call service from `/.well-known/matrix/client`. Restart Element or reload the page if a call still tries the old address.
