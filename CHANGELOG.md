# Changelog

All notable changes to this project are documented here. Both images share one version number. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## Unreleased

## 0.5.0 - 2026-12-31

### Reliability

- Validate the intended scheduled archive and report recovery alternatives separately. Add isolated restore drills and optional PostgreSQL cluster identity checks.
- Compare requested and effective settings, MAS templates and Docker mappings. Add strict preflight, RTC participant waits and an optional LiveKit shutdown interval.

### Optional integrations

- Add support discovery, Element Web exclusive calling, local and locked Element Admin profiles, a startup summary and a private Hookshot example.
- Export textfile metrics and provide alert rules and a PostgreSQL exporter example. Keep the current web client, admin, login, database and TURN defaults.

### Verification

- Exercise browser authentication, two-client relay calls, S3-compatible media recovery and bridge delivery in isolated labs. Test portable AMD64 to ARM64 recovery.
- Refresh the Python packaging tools, AWS libraries and Rust builder. Add optional weekly rebuilds, SARIF and publication provenance. Public image distribution stays AMD64.

Read the [operator guide](docs/0.5.0.md) before enabling new options.

## 0.4.2 - 2026-12-29

### Reliability

- Validate scheduled archive metadata and size, with optional full verification. Report pending uploads by original image version and block upgrades until the queue is clear.
- Prune completed retries under the rotation lock. Keep chat and calls running if an optional maintenance worker exhausts startup retries.
- Report rendered RTC proxy peers separately from Suite trust settings.
- Add a one-off upload retry helper and an optional native Synapse-to-MAS migration rehearsal. Require explicit acceptance of migration warnings for a real import.
- Remove the partial archive and temporary database copy when a container stops during a backup. Clean up copies left by a forced kill, including partial archives from earlier releases, at the next rotation.
- Log why a scheduled backup or upload failed and when a backup is waiting for healthy services. Name the file that a backup rejects.

### Maintenance

- Pin SoupSieve 4.1.6 and Tornado 6.6.2 with wheel hashes. Keep the existing MAS fork and service defaults.
- Add optional read-only digest and dependency review. Run the same upgrade, migration, recovery and vulnerability policy checks for component candidates and releases.

## 0.4.1 - 2026-12-29

### Reliability

- Resume new Suite installations interrupted before key generation. Keep existing identity checks for established volumes.
- Separate local scheduled backups from offsite retries. Add optional upload backlog limits, disk and archive age checks and proxy diagnostics.
- Record external PostgreSQL database OIDs and add guarded offline portable export.
- [Stage 0.2.8 cold backups](docs/upgrading.md#recover-a-028-cold-backup) and test direct upgrades with customizations, active sessions and RTC authorization.
- Compare package-level security findings and optionally rescan older deployed releases. See [policy options](docs/maintenance.md#release-security-monitoring).

### Upgrade

Keep existing authentication settings, database backend, TURN selection, mounts and overrides. Resolve pending uploads with the original images before upgrading. No new listeners or services are required. [Review the upgrade checklist](docs/upgrading.md).

## 0.4.0 - 2026-12-28

### Added

- Optional Synapse S3 provider and separate local and remote media lifetimes.
- Optional LiveKit TURN for MatrixRTC with UDP and TLS profiles.
- External PostgreSQL 17 with verified TLS, endpoint guards and portable recovery.
- Encrypted restic uploads, standalone Synapse import using syn2mas and rollback staging.
- Separate ARM64 build workflow using the same PENALTE MAS source revision.

### Upgrade

- [Review the upgrade notes](docs/upgrading.md#031-to-040) and [optional features](docs/infrastructure.md). No new service, retention policy or network listener is enabled by default.

## 0.3.1 - 2026-12-28

### Added

- [Upgrade preflight and MAS template checks](docs/maintenance.md#check-an-upgrade) using read-only source mounts and the candidate service binaries.
- Private native Synapse, MAS and LiveKit metrics, Prometheus scrape configuration and two Grafana dashboards.
- Daily verified backup rotation, local statistics, public DNS, discovery, certificate and RTC diagnostics.
- MAS registration invitations through the native CLI and Admin API.
- Daily rescanning of the latest release inventories for new high and critical advisory IDs.

### Upgrade

- Both monitoring and scheduling require explicit opt-in. Read the [upgrade guide](docs/upgrading.md#030-to-031) before changing images.

## 0.3.0 - 2026-12-28

### Security review

- Remove the inherited gosu helper and refresh system packages in Suite. Trivy reports remaining high-severity dependencies. It flags [libxml2 CVE-2026-6653](https://security-tracker.debian.org/tracker/CVE-2026-6653) as critical. Debian lists the Trixie package as affected and classifies this as a minor issue. See the image-reports workflow artifact for the build-specific inventory.

### Added

- [matrixctl](docs/operations.md) for health, configuration, local accounts, registrations, LiveKit room counts and verified backup and restore on both hosts.
- Automatic Synapse bridge registration from /data/appservices, preserving RTC and manual registrations.
- Optional first-run MAS administrator and QR and federation selectors in Compose and Unraid.
- Daily component reviews, candidate builds, security reports and CycloneDX inventories for both images.

### Changed

- Validate native configuration at startup, report readiness and reduce routine Synapse log traffic. Keep custom logging and explicit YAML overrides.
- Retain the component versions and PENALTE authentication fork from 0.2.8. Review [upgrade precautions](docs/upgrading.md#028-to-030) before restarting.

## 0.2.8 - 2026-12-28

### Security

- Update Synapse to 1.167.1, Element Web to 1.12.38 and the PENALTE MAS fork to 1.31.1-penalte.1, following [ESS Community 26.12.4](https://github.com/element-hq/ess-helm/releases/tag/26.12.4). The fork retains optional provider reauthentication and updates lettre and Wasmtime.

### Changed

- Update Sable to 26.12.5, Ketesa to 1.6.0, Element Admin to 0.1.22 and LiveKit to 1.14.1. The default client, admin interface and sign-in policies are unchanged.
- Refresh the commented configuration examples. Existing overrides stay in place. Review [the upgrade notes](docs/upgrading.md#027-to-028) for custom MAS integrations.

### Fixed

- Lowercase OIDC usernames when creating Matrix IDs so mixed-case provider usernames can register. Existing Matrix IDs, display names and explicit template overrides stay unchanged.

## 0.2.7 - 2026-12-13

### Added

- Select Sable 26.12.3 at `/` with [`MATRIX_WEB_CLIENT=sable`](docs/configuration.md#web-client). Element Web remains the default. Compose and Unraid expose the same choice independently of the administration interface.
- Matrix Suite creates missing files in `config/` from the commented examples. Existing overrides stay untouched. The [Sable example](docs/examples/sable.yaml) covers its bundled configuration schema.

### Changed

- Matrix Suite rejects conflicting default homeservers in Element Web, Sable and Element Admin. Review the [upgrade notes](docs/upgrading.md#026-to-027) before switching.
- Local password login remains the default. The optional OIDC button uses `Single sign-on` unless you set a provider name.
- The password sign-in check now rejects a MAS configuration where every OIDC provider is disabled and passwords are off.

## 0.2.6 - 2026-12-12

### Added

- Choose Ketesa 1.5.2 (default), Element Admin or no administration frontend with `MATRIX_ADMIN_UI`. Ketesa uses the configured homeserver and supports [local customization](docs/examples/ketesa.yaml).

### Changed

- Existing installations default to Ketesa on upgrade. Set `MATRIX_ADMIN_UI=element` to keep Element Admin. Full nginx overrides must include the new `@ADMIN_UI@` selector from the bundled template.

### Documentation

- Clarified the admin interface upgrade, safe upgrades, Compose settings and how to verify fresh sign-in and provider logout separately.

## 0.2.5 - 2026-12-12

### Added

- Optional fresh upstream sign-in for OAuth and compatibility SSO approvals through [PENALTE MAS](https://github.com/penalte/matrix-authentication-service). Set `MATRIX_OIDC_FORCE_REAUTH=true` to enable it.
- Configure signed provider logout notifications with `MATRIX_OIDC_BACKCHANNEL_LOGOUT`. Both changes preserve the default sign-in behavior. See [OIDC configuration](docs/configuration.md#optional-openid-connect).

## 0.2.4 - 2026-12-12

### Fixed

- Check persistent keys and database files on restart, restrict private previews and redact Redis credentials. See [upgrade instructions](docs/upgrading.md) for nginx overrides and token rotation.
- Verify both releases before promoting tags and support retrying partial publication with matching images.
- Check every service environment for inherited OIDC secrets during smoke tests.

### Added

- `docs/examples/` has an example of every override file in `config/`, for Synapse, MAS, Element Web, Element Admin, Synapse's registration of matrix-rtc, PostgreSQL, LiveKit and lk-jwt-service. Each lists every setting you can change, commented out, with defaults and notes. `docs/examples/generate.py` writes the Synapse, MAS and PostgreSQL examples from each project's own list of settings, and checks the others against theirs.
- Each release is also tagged `latest`. The **Move latest** workflow points it at an existing release, such as an earlier one to roll back to.

## 0.2.3 - 2026-12-11

Single sign-on creates accounts without a confirmation screen, and `mas.yaml` can change the provider by its id. The Unraid templates carry their saved-template names. [Upgrading](docs/upgrading.md#022-to-023) needs no changes to your settings.

### Changed

- The first single sign-on creates the Matrix account without MAS's confirmation screen, with the display name and email address from the provider. `mas.yaml` can bring the screen back; see [Changing how sign-in works](docs/configuration.md#changing-how-sign-in-works).
- In override files, a list whose default items have an `id`, such as MAS's `upstream_oauth2.providers`, merges item by item, so `mas.yaml` can change the generated provider without repeating its client secret. Other lists still replace the default.
- matrix-suite refuses a `mas.yaml` that turns off password sign-in when no single sign-on provider is set.
- The Unraid templates are now `templates/my-matrix-suite.xml` and `templates/my-matrix-rtc.xml`, the names Docker Manager gives a container's saved settings, so they can be copied without renaming. Their template URLs changed to match.
- The Unraid guide warns that a second copy of a template with the same container name makes **Edit** open its blank fields, which **Apply** then saves over the container's settings.

## 0.2.2 - 2026-12-11

Single sign-on can take its client secret from the Unraid template. [Upgrading](docs/upgrading.md#021-to-022) needs no changes to your settings.

### Added

- Icons for the Unraid templates: a chat bubble for matrix-suite and a video camera for matrix-rtc.
- `MATRIX_OIDC_CLIENT_SECRET`, a masked **OIDC client secret** field in the Unraid template, so single sign-on needs no file in the root-only secrets folder. `/data/secrets/oidc` still works.

### Changed

- The images on GHCR are public, so pulling them no longer needs a GitHub sign-in.

## 0.2.1 - 2026-12-11

A branding folder for Element Web and cleaner startup logs. [Upgrading](docs/upgrading.md#020-to-021) needs no changes to your settings.

### Added

- OCI labels with each image's release version, commit and documentation link.
- Each release publishes a GitHub release with its changelog section.
- Contributing guide, issue forms, pull request template and Dependabot updates for base images and GitHub Actions.
- A `branding/` folder in matrix-suite's data directory, served at `/branding/`. Element Web picks up a logo, background, welcome page and home page placed there, with no configuration.
- Guide to customizing Element Web from the data directory.

### Changed

- Synapse uses a generated macaroon secret in `/data/secrets/synapse-macaroon` and an explicit trusted key server, so it starts without configuration warnings. User sessions are unaffected, because MAS issues them.
- supervisord no longer logs a critical warning on every start.

### Removed

- Migration of previews and native overrides from development builds that predate 0.1.0. Such installations should upgrade through 0.2.0.

## 0.2.0 - 2026-12-11

Calls now run in a separate image. Read [Upgrading](docs/upgrading.md#010-to-020) before updating.

### Added

- `matrix-rtc` image with LiveKit and lk-jwt-service, to run calls on a separate host such as a VPS, or next to matrix-suite.
- `MATRIX_RTC_URL` and `MATRIX_RTC_INTERNAL_URL` on matrix-suite, to point Synapse and clients at matrix-rtc.
- Unraid template, Compose file and `.env` example for matrix-rtc.
- Deployment guide with DNS, reverse proxy, firewall and TURN setup, and the security model of the call tokens.
- Template validation in CI, and a smoke test that runs both images together, including an outage of matrix-rtc.

### Changed

- Synapse forwards call-token requests to matrix-rtc, authenticated with the existing `rtc-hs` token.
- matrix-suite exposes only its HTTP port. Its health check no longer depends on calls.
- Calls are optional. Without `MATRIX_RTC_URL`, matrix-suite advertises no call service.
- The call service's application-service namespace covers only the homeserver's own users.
- Compose files moved to `deploy/matrix-suite/` and `deploy/matrix-rtc/`, and run the published release by default.
- Sources moved to `images/shared/`, `images/matrix-suite/` and `images/matrix-rtc/`.
- The repository is now `penalte/matrix-stack`, renamed from `penalte/matrix-suite`. Image names are unchanged.
- Unraid templates follow Docker Manager's conventions for shown and advanced settings.
- The publish workflow releases both images under one version, and checks that neither version exists before pushing either.

### Removed

- LiveKit, lk-jwt-service and the `30001/tcp` and `30002/udp` media ports from matrix-suite.
- `MATRIX_RTC_NODE_IP` from matrix-suite. Set it on matrix-rtc.

## 0.1.0 - 2026-12-10

First release: Synapse, Matrix Authentication Service, Element Web, Element Admin, LiveKit, lk-jwt-service and PostgreSQL in one image, with a Compose file and an Unraid template.
