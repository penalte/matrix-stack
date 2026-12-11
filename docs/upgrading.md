# Upgrading

Back up matrix-suite's data directory before any upgrade, and run the same release on both images.

## 0.2.1 to 0.2.2

Set both images to `0.2.2` and restart them. No settings change.

matrix-suite gains `MATRIX_OIDC_CLIENT_SECRET` for the single sign-on client secret. An existing `/data/secrets/oidc` keeps working. On Unraid, the new **OIDC client secret** field appears when you re-add matrix-suite from the updated [template](../templates/matrix-suite.xml) with the same appdata path and settings. You can instead add the variable to the existing container under **Add another Path, Port, Variable**.

## 0.2.0 to 0.2.1

Set both images to `0.2.1` and restart them. No settings change.

On its first start, matrix-suite creates the `branding/` folder for [Element Web customization](configuration.md#your-own-logo-images-and-pages) and a new Synapse secret, `secrets/synapse-macaroon`. Sessions carry over.

An installation that still runs a development build from before 0.1.0 must start 0.2.0 once before 0.2.1.

## 0.1.0 to 0.2.0

In 0.2.0, calls move out of matrix-suite into the new matrix-rtc image, which can run on another host. Chat data, accounts and sessions carry over unchanged. Calls stop until matrix-rtc is running, and calls in progress during the upgrade end. These steps also take 0.1.0 straight to the latest release.

### 1. Prepare

1. Choose where matrix-rtc runs: a host with a public IP, such as a VPS, or the current host with the media ports forwarded.
2. Create a DNS record for its own hostname, such as `rtc.example.org`. See [Deployment](deployment.md#1-dns).
3. Stop matrix-suite and back up its data directory.

### 2. Update matrix-suite

**Unraid.** Edit the container:

- set **Repository** to `ghcr.io/penalte/matrix-suite:0.2.2`;
- remove the `30001/tcp` and `30002/udp` port mappings and the **LiveKit advertised IP** variable (`MATRIX_RTC_NODE_IP`);
- add the variable `MATRIX_RTC_URL` with your call hostname, such as `https://rtc.example.org`.

You can instead re-add the container from the updated [template](../templates/matrix-suite.xml) with the same appdata path and settings.

**Compose.** The Compose file moved to `deploy/matrix-suite/` and now runs the published release by default:

1. Stop the old project from the repository root with `docker compose down`.
2. Copy your `.env` to `deploy/matrix-suite/.env` and compare it with the new [`.env.example`](../deploy/matrix-suite/.env.example).
3. Set `MATRIX_DATA_PATH` to your existing data directory, such as `../../data`, and `MATRIX_IMAGE` to `ghcr.io/penalte/matrix-suite:0.2.2` or a local build.
4. Add `MATRIX_RTC_URL` and remove `MATRIX_RTC_NODE_IP`.
5. Start it from `deploy/matrix-suite/` with `docker compose up -d`. The container is now named `matrix-suite`.

On its first start, matrix-suite warns about settings that moved:

| Warning about | What to do |
|---|---|
| `MATRIX_RTC_NODE_IP` | Set it on matrix-rtc instead, if you need it |
| `config/livekit.yaml`, `config/rtc-auth.yaml` | Move any changes you made to the same files on matrix-rtc |

After matrix-rtc works, you can delete those two files and `secrets/livekit-api` from matrix-suite. matrix-rtc generates its own LiveKit secret.

### 3. Install matrix-rtc

matrix-suite keeps its existing `rtc-as` and `rtc-hs` tokens. Copy them to matrix-rtc and start it as described in [Deployment](deployment.md#3-copy-the-call-tokens), or on Unraid in [Install matrix-rtc on Unraid](unraid.md#install-matrix-rtc-on-unraid).

### 4. Update the reverse proxy and firewall

- The chat hostname no longer serves `/livekit/`. Its proxy needs no other change.
- Add a proxy host for the call hostname, with WebSockets enabled.
- Forward or open `30001/tcp` and `30002/udp` to the host that runs matrix-rtc, and close them on the old host if it no longer runs it.

### 5. Verify

Follow [Verify](deployment.md#7-verify). Clients pick up the new call service from `/.well-known/matrix/client`. Restart Element or reload the page if a call still tries the old address.
