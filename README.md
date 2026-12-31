<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
  <img src="docs/assets/banner-light.svg" alt="PENALTE Matrix Stack — self-hosted chat and calls" width="100%">
</picture>

<p align="center">
  <a href="https://github.com/penalte/matrix-stack/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/penalte/matrix-stack?label=Release&amp;color=d9491a"></a>
  <a href="https://github.com/penalte/matrix-stack/actions/workflows/image.yml"><img alt="Container images" src="https://github.com/penalte/matrix-stack/actions/workflows/image.yml/badge.svg?branch=main"></a>
  <a href="LICENSE"><img alt="License AGPL-3.0-only" src="https://img.shields.io/badge/license-AGPL--3.0--only-0a8067"></a>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#what-you-can-run">Features</a> ·
  <a href="#first-start-checklist">Checklist</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#images">Images</a> ·
  <a href="#documentation">Guides</a> ·
  <a href="#components">Versions</a>
</p>

**PENALTE Matrix Stack** runs Matrix chat and calls in two Docker images. Run both on one host, or keep chat at home and put calls on a small VPS. Only the call host needs open media ports.

## Install

<p align="center">
  <a href="docs/unraid.md"><img src="docs/assets/install-unraid.svg" alt="Unraid Docker Manager" width="32%"></a>
  <a href="#quick-start"><img src="docs/assets/install-compose.svg" alt="Docker Compose quick start" width="32%"></a>
  <a href="docs/platforms.md"><img src="docs/assets/install-platforms.svg" alt="NAS and virtual machine guides" width="32%"></a>
</p>

[Synology](docs/platforms.md#synology) · [QNAP](docs/platforms.md#qnap) · [UGREEN](docs/platforms.md#ugreen) · [Proxmox VE](docs/platforms.md#proxmox-ve) · [Other Docker hosts](docs/platforms.md#other-docker-hosts) · [Download a release](https://github.com/penalte/matrix-stack/releases/latest)

## What you can run

| Service | Included and optional features |
|:---:|---|
| <img src="templates/icons/matrix-suite.svg" width="44" alt=""><br>**Suite** | **Chat and accounts.** `matrix-suite` includes Synapse, Matrix Authentication Service (MAS), PostgreSQL, Element Web and Ketesa. Choose Sable or Element Admin, or add OpenID Connect, QR login, bridges, external PostgreSQL and S3 media. |
| <img src="templates/icons/matrix-rtc.svg" width="44" alt=""><br>**RTC** | **Voice and video.** `matrix-rtc` runs LiveKit and lk-jwt-service for call tokens. Enable [LiveKit TURN](docs/infrastructure.md#livekit-turn) for restricted networks. Suite supports a separate [external relay](docs/deployment.md#turn-relay) for legacy calls. |

Both images support [private metrics](docs/maintenance.md#private-monitoring), [scheduled backups](docs/maintenance.md#scheduled-backups) and [encrypted off-host copies](docs/infrastructure.md#encrypted-off-host-backups). Enable only the options you need.

## First start checklist

> [!IMPORTANT]
> **Early development.** Evaluate with a fresh data directory. This project packages upstream components independently of Element's official Element Server Suite. For an existing installation, start with the [upgrade guide](docs/upgrading.md) and [offline preflight](docs/maintenance.md#check-an-upgrade).

- [ ] Choose the [server name](docs/configuration.md#server-name-and-discovery) that will appear in user IDs. It becomes permanent on first start.
- [ ] Use the same [release](#images) for both services. Give each a separate, persistent data directory.
- [ ] For calls, prepare two DNS names such as `chat.example.org` and `rtc.example.org`. Configure HTTPS and WebSockets for each. The two services must reach each other over HTTPS.
- [ ] On [one host](docs/deployment.md#running-both-on-one-host), keep Suite on `8080` and set `MATRIX_HTTP_PORT=8081` for RTC. Keep both HTTP ports private.
- [ ] Allow `30001/tcp` and `30002/udp` on the **call host**. Check any router and provider firewalls too.

For chat alone, leave `MATRIX_RTC_URL` empty and start only Suite. PostgreSQL is included.

## Quick start

Use [Docker Compose v2](docs/platforms.md#other-docker-hosts) with the project folders from a [release](https://github.com/penalte/matrix-stack/releases/latest). These commands assume a fresh install and start from the repository root on each host. Skip the copy commands if you already have `.env` files.

1. **Prepare the homeserver.** In the Suite directory, copy the example and edit `.env` before starting.

   ```sh
   cd deploy/matrix-suite
   cp .env.example .env
   ```

   Set `MATRIX_SERVER_NAME`, `MATRIX_PUBLIC_URL` and `MATRIX_RTC_URL`. Start Suite, point the chat proxy at its HTTP listener and [create your first administrator](docs/deployment.md#2-start-matrix-suite-on-the-homeserver-host).

   ```sh
   docker compose up -d
   docker compose ps
   ```

2. **Copy the two call tokens.** Suite creates `rtc-as` and `rtc-hs` in `data/secrets/` by default. [Copy both files securely](docs/deployment.md#3-copy-the-call-tokens) into RTC's own `data/secrets/` before starting it. Keep them private. These tokens let the call service act for your users.

3. **Prepare the call host.** Use the RTC project on that host.

   ```sh
   cd deploy/matrix-rtc
   cp .env.example .env
   ```

   Set the same three addresses in `.env`. Check that `MATRIX_DATA_PATH` points to the directory containing `secrets/` and that the host HTTP port is free.

   ```sh
   docker compose up -d
   docker compose ps
   ```

4. **Verify chat and calls.** Point the RTC reverse proxy at its HTTP listener with WebSockets enabled. Check both containers report `healthy`, [verify discovery](docs/deployment.md#7-verify), sign in and place a call between two networks.

The [deployment guide](docs/deployment.md) includes reverse proxy examples, firewall rules, coturn and verification. On Unraid, use the [Docker Manager templates](docs/unraid.md).

## Screenshots

These screenshots use disposable accounts and fictional data on a local setup. Select an image for the full-size view.

| **[Element Web](docs/configuration.md#web-client)** · default client | **[Sable](docs/configuration.md#web-client)** · optional client |
|---|---|
| [![Element Web with a private room for photo walk notes](docs/assets/screens/element.png)](docs/assets/screens/element.png) | [![Sable with a print day announcement in Porto photo club](docs/assets/screens/sable.png)](docs/assets/screens/sable.png) |
| **[Matrix Authentication Service](docs/configuration.md#sign-in)** · consent | **[Ketesa](docs/configuration.md#administration-interface)** · administration |
| [![MAS showing the permissions requested by Ketesa](docs/assets/screens/mas.png)](docs/assets/screens/mas.png) | [![Ketesa showing four example accounts](docs/assets/screens/ketesa.png)](docs/assets/screens/ketesa.png) |

## Architecture

```mermaid
flowchart LR
    clients["Element Web or Sable<br/>Element X"]
    subgraph home["Homeserver host"]
        proxy1["HTTPS proxy<br/>chat.example.org"] --> suite["matrix-suite<br/>Synapse · MAS · Element · PostgreSQL"]
    end
    subgraph vps["Call host"]
        proxy2["HTTPS proxy<br/>rtc.example.org"] --> rtc["matrix-rtc<br/>LiveKit · lk-jwt-service"]
    end
    clients -- "chat and sign-in" --> proxy1
    clients -- "call signaling" --> proxy2
    clients -- "audio and video<br/>30001/tcp · 30002/udp" --> rtc
    suite -- "call token requests" --> proxy2
    rtc -- "membership checks" --> proxy1
```

- Chat, sign-in and administration stay on the homeserver host.
- Phones and browsers send call media straight to matrix-rtc, so only the call host needs open media ports.
- Synapse forwards call-token requests to matrix-rtc with a shared application-service token, and matrix-rtc checks room membership with Synapse.
- If matrix-rtc is down, calls fail and chat keeps working. Each image's health check covers only its own services.

## Images

| Image | Contains | Ports |
|---|---|---|
| `ghcr.io/penalte/matrix-suite` | Synapse, MAS, Element Web or Sable, administration interface, PostgreSQL | `8080/tcp` for the reverse proxy |
| `ghcr.io/penalte/matrix-rtc` | LiveKit, lk-jwt-service | `8080/tcp` for the reverse proxy, `30001/tcp` and `30002/udp` for media |

Both images are released together under one version. Always run the same tag on both.

**0.5.0** adds [call-aware upgrade checks, restore drills and optional integrations](docs/0.5.0.md). The examples on this branch target 0.5.0. Use local builds until the matching release appears in [Releases](https://github.com/penalte/matrix-stack/releases). Read the [upgrade notes](docs/upgrading.md) before switching images.

- `X.Y.Z` tags, such as `0.4.2`, are releases and never change.
- `latest` is a movable tag. A release or rollback can change its target, so update both images together and read [Upgrading](docs/upgrading.md) first.
- `edge` is the most recent published build of `main`. Each published build is also tagged with its commit SHA.
- The published images use `linux/amd64`. [Native ARM64 builds](docs/infrastructure.md#arm64-builds) are optional.

## Scope

The stack targets personal, family and small-community servers that one administrator runs.

- One matrix-suite container serves one homeserver with bundled or optional external PostgreSQL. It does not run Synapse workers or scale across hosts.
- One matrix-rtc container serves the calls of one homeserver.
- [Local username and password sign-in](docs/configuration.md#local-accounts) works by default. You can add [OpenID Connect](docs/configuration.md#optional-openid-connect) for single sign-on.
- Environment variables configure the deployment. YAML overrides customize the services and clients. See [which settings are locked](docs/configuration.md#which-settings-are-locked).

For larger or supported deployments, use Element's official Element Server Suite.

## Documentation

| Guide | Covers |
|---|---|
| [Deployment](docs/deployment.md) | DNS, reverse proxies, firewall, sharing tokens, one-host setups, verification and the security model |
| [Configuration](docs/configuration.md) | Every environment variable, editable overrides, secrets, previews and Element Web customization |
| [Choosing settings](docs/customization.md) | Family and community examples, sign-up rules, federation, privacy and Element Web preferences |
| [Unraid](docs/unraid.md) | Installing both templates in Docker Manager |
| [NAS and virtual machines](docs/platforms.md) | Synology, QNAP, UGREEN, Proxmox VE and other Docker hosts |
| [Operations](docs/operations.md) | Administrators, bridges, backup and recovery |
| [Maintenance](docs/maintenance.md) | Preflight, MAS templates, private metrics, invitations, scheduled backups and recovery checks |
| [Optional infrastructure](docs/infrastructure.md) | S3 storage, external PostgreSQL, TURN, migration, restic and ARM64 |
| [Upgrading](docs/upgrading.md) | Steps between releases, including from 0.1.0, where calls ran inside matrix-suite |
| [Development](docs/development.md) | Building, testing and releasing the images |
| [Contributing](CONTRIBUTING.md) | Reporting problems and proposing changes |
| [Security policy](SECURITY.md) | Reporting vulnerabilities |
| [Changelog](CHANGELOG.md) | Changes in each release |

## Components

| Component | Version | Image | Role |
|---|---|---|---|
| [Synapse](https://github.com/element-hq/synapse) | 1.167.1 | matrix-suite | Matrix homeserver |
| [Matrix Authentication Service](https://github.com/penalte/matrix-authentication-service/tree/1.31.1-penalte.1) | 1.31.1-penalte.1 | matrix-suite | Sign-in with optional [fresh upstream authentication](docs/configuration.md#optional-openid-connect) |
| [Element Web](https://github.com/element-hq/element-web) | 1.12.38 | matrix-suite | Browser client at `/` |
| [Sable](https://git.sable.moe/SableClient/sable-next) | 26.12.5 | matrix-suite | Optional browser client at `/` |
| [Ketesa](https://github.com/etkecc/ketesa) | 1.6.0 | matrix-suite | Default administration at `/admin/` |
| [Element Admin](https://github.com/element-hq/element-admin) | 0.1.22 | matrix-suite | Optional administration at `/admin/` |
| [PostgreSQL](https://www.postgresql.org/) | 17 | matrix-suite | Separate Synapse and MAS databases |
| [Synapse S3 provider](https://github.com/matrix-org/synapse-s3-storage-provider) | 1.7.0 | matrix-suite | Optional object storage for local media |
| [restic](https://github.com/restic/restic) | 0.20.0 | both | Optional encrypted backup repository |
| [LiveKit](https://github.com/livekit/livekit) | 1.14.1 | matrix-rtc | Call media and signaling |
| [lk-jwt-service](https://github.com/element-hq/lk-jwt-service) | 0.11.0 | matrix-rtc | Call tokens for the homeserver's users, with a small [routing patch](images/matrix-rtc/build/patch-lk-jwt-service.py) |

Set [`MATRIX_WEB_CLIENT`](docs/configuration.md#web-client) to `element` (default) or `sable`. Sable is available from 0.2.7.

Set [`MATRIX_ADMIN_UI`](docs/configuration.md#administration-interface) to `ketesa` (default), `element` or `none`. Ketesa manages only the configured homeserver.

We compare component versions with [ESS Community 26.12.4](https://github.com/element-hq/ess-helm/blob/26.12.4/charts/matrix-stack/values.yaml). This stack keeps its MAS fork and LiveKit 1.14.1. Element Admin is built with a subpath patch for its assets, router and OAuth callback.

## License

Project files are available under [AGPL-3.0-only](LICENSE). Upstream components keep their own licenses.
