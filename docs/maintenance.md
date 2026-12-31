# Maintenance

See the [0.5.0 operator guide](0.5.0.md) for strict checks, call waits, restore drills and alerts.

## Check an upgrade

Use the trusted candidate image on each Docker host. From the repository root, run these commands on the corresponding hosts. For a local build substitute its actual tag.

```sh
python3 deploy/preflight.py matrix-suite ghcr.io/penalte/matrix-suite:0.5.0
python3 deploy/preflight.py matrix-rtc ghcr.io/penalte/matrix-rtc:0.5.0
```

The Python helper reads the existing container's Matrix environment and mount locations. It supplies credentials to the candidate through Docker's environment and mounts the source read-only. Only use images you trust with this data. It requires a single /data mount without nested mounts. For an installation using a Docker-compatible environment file you can also run the candidate directly.

```sh
docker run --rm --network none --tmpfs /data --tmpfs /run \
  --mount type=bind,source=/srv/matrix-suite,target=/source,readonly \
  --env-file /srv/matrix-suite.env --entrypoint matrixctl \
  ghcr.io/penalte/matrix-suite:0.5.0 preflight
```

Substitute the RTC image and its own settings on the call host. Include the existing read-only /backup mount even if scheduling is paused. Preflight can only see pending uploads on attached storage. It reports counts by original version and stops if any remain. Use absolute paths. Preflight refuses a writable /source or a nonempty or non-tmpfs /data. The candidate copies settings, credentials, signing material, custom templates and identity markers to memory. It checks PostgreSQL major 17, regenerates configuration, compares previews and invokes nginx and the relevant native Synapse, MAS or LiveKit checks. It does not start PostgreSQL, run migrations, restart containers or contact the identity provider. Allow memory for the copied files. Symlinks and special files in copied trees are rejected. External custom mounts need separate validation.

Review changes to the reported preview files, especially custom listener lists and full nginx overrides. Native checks can reject incompatible settings, but cannot detect every ignored field. Keep a complete backup and test sign-in, branding, message history and a real call after upgrading.

### MAS templates

```sh
docker exec matrix-suite matrixctl templates check
```

The command compares configured templates against the bundled MAS templates and runs the fork's own render tests as the MAS user. Output names changed or missing files without printing template contents. Custom branding can differ intentionally. Render failures exit nonzero. Starting with 0.3.1, the suite saves bundled SHA-256 hashes in config-effective/mas-template-hashes.json. Candidate preflight can then highlight upstream changes to local overrides. Earlier releases lack this baseline. Compare the reported files manually. No command rewrites your templates.

## Private monitoring

Enable MATRIX_METRICS=true on a trusted container network. The three dedicated listeners are unauthenticated. Do not forward them through the public reverse proxy. Keep untrusted containers off the monitoring network and avoid host networking. For host-local scraping the optional Compose overlay enables monitoring and publishes only to loopback.

```sh
docker compose -f compose.yaml -f compose.metrics.yaml up -d
```

Run it from each deployment directory. Use the same files on subsequent recreations. For separate hosts, use a protected monitoring network or authenticated tunnel between collectors. Each host's loopback is local to that host.

| Service | Container port | Path |
|---|---:|---|
| Synapse | 9090 | /_synapse/metrics |
| MAS | 9091 | /metrics |
| LiveKit | 9092 | /metrics |

LiveKit listens internally on loopback port 19092. The RTC nginx listener on 9092 proxies only /metrics. Full nginx overrides must include /run/matrix-rtc/metrics.conf inside the http block. Review custom Synapse or MAS listeners and telemetry overrides because YAML takes precedence. Avoid defining another listener on these ports.

Merge the [scrape jobs](../deploy/monitoring/prometheus.yml) into Prometheus, setting addresses reachable from the collector. Keep the job names. In Grafana import [Suite](../deploy/monitoring/matrix-suite.json) and [RTC](../deploy/monitoring/matrix-rtc.json), selecting the Prometheus data source. Some panels require traffic and two or more samples. MAS error rates cover HTTP failures and are not counts of failed passwords.

## Statistics and public diagnostics

```sh
docker exec matrix-suite matrixctl stats
docker exec matrix-rtc matrixctl stats
docker exec matrix-suite matrixctl doctor public
docker exec matrix-rtc matrixctl doctor public
```

Suite counts MAS users, known Synapse rooms and database sizes, then walks the media directory. This can take time on a large library. RTC reports rooms and participants. Both report free space. Plain doctor remains local. The public variant additionally checks DNS, validates HTTPS certificates, prints days remaining, verifies homeserver and call discovery, MAS issuer and Matrix versions, and queries RTC authorization health when configured. It uses the container's network perspective and cannot prove external media connectivity.

## Scheduled backups

Add a separate, private, writable /backup mount on each host. Each role should have its own backup location outside the data tree. Nested directories would recursively include the backup itself. Supply MATRIX_BACKUP_TIME=03:15 for daily backups at 03:15 UTC. MATRIX_BACKUP_KEEP defaults to 7, with a range of 1–365. Leave the time blank to disable scheduling. Supervisor starts the scheduler only when enabled. It waits for healthy services, catches up after the configured time on the same UTC day and retries failures after 15 minutes. Check container logs for the verified destination or the reason for a failure.

```sh
docker exec matrix-suite matrixctl backup rotate
docker exec matrix-rtc matrixctl backup rotate
```

These commands trigger the same rotation immediately, even without a schedule. Each verified timestamped directory under /backup/scheduled-matrix-suite or /backup/scheduled-matrix-rtc counts toward retention and satisfies that day's schedule. Rotation removes older managed directories only after verification. Plain matrixctl backup remains a separate one-off backup. Keep enough space for a new full archive, the retained copies and temporary PostgreSQL files. A backup interrupted by a normal container stop removes its partial archive and temporary database copy. After a forced kill or power loss, the next rotation removes the partial archive, and the next backup in the same container removes the database copy.

For recovery, mount one timestamped directory directly as /backup:ro, and follow the [restore instructions](operations.md#backup-and-recovery) with the matching original image. Save the environment and external mounts separately. Test restores and keep protected off-host copies.

## MAS invitations

```sh
docker exec matrix-suite matrixctl tokens create --usage-limit 1 --expires-in 86400
docker exec -it matrix-suite matrixctl tokens list
docker exec -it matrix-suite matrixctl tokens revoke TOKEN_ID
```

Issuance uses the native MAS CLI. Defaults are one use and 24 hours. Treat the printed invitation as a secret. List and revoke prompt for an existing MAS Admin API access token with the urn:mas:admin scope. For automation use stdin. The list prints IDs, validity, usage and expiry without exposing existing codes. Revoke uses the ID, not the invitation code.

Issuing an invitation does not enable registration or change OIDC policy. Review the MAS account and provider registration settings separately before inviting people.

## Backup health

Run `matrixctl doctor` for local checks and advisory output about disk space, scheduled archives and the proxy trust setting. Suite checks its configured range against rendered nginx. RTC reports trusted peers found in the main nginx file. Check included files separately. MATRIX_PROXY_CIDR applies only to Suite. Compare the configured range with the actual immediate proxy before making any change. Never derive trust from a client-supplied forwarding header. The diagnostics do not change trust or verify what the outer proxy sends.

Run `matrixctl backup status` for a strict scheduled-backup check. It exits unsuccessfully for unavailable storage, missing or invalid schedule metadata, a newest archive older than 26 hours or in the future, pending uploads or less than 10% free space. The fast check validates role, version, timestamp, backup type, checksum format and basic tar size, including a recorded length on new backups. It cannot detect all content changes. Run `matrixctl backup status --deep` for checksum and archive verification of the newest scheduled copy using its original version. A backup or upload worker that exhausts startup retries also fails the strict check. Review supervisor logs and restart the affected worker after correcting the cause. Neither scheduling nor the strict check is part of container health by default.

When scheduled offsite uploads are enabled, a separate supervised process retries failed uploads every 15 minutes. Local scheduling checks the clock every 30 seconds. Pending archives are excluded from retention until uploaded. To bound growth, optionally set MATRIX_PENDING_LIMIT to 1 through 365 on either role. At that count rotation pauses until space in the queue is available. The default 0 preserves unlimited pending copies. Alert on pending uploads and available disk, especially when using this limit. Manual rotation still attempts immediate upload. Finish pending uploads before upgrading.

### Retry an older upload

Successful retries reapply retention under the rotation lock. Prefer the original automatic uploader. If that is unavailable, stop the original role during maintenance to prevent concurrent uploads. From the repository root, mount just the affected timestamp directory writable and use the exact original image and repository configuration.

```sh
docker run --rm -i --network none \
  -v /srv/backups/scheduled-matrix-suite/TIMESTAMP:/backup \
  -v /srv/offsite:/offsite:ro -v /srv/repository:/repository \
  --entrypoint python3 ghcr.io/penalte/matrix-suite:0.4.1 - < deploy/retry-upload.py
```

For remote storage allow the required network and omit the local repository mount. For RTC substitute its directory and matching image. The helper verifies the archive through the original CLI and clears the pending marker only after success. It leaves local copies for the next rotation. Verify the repository and rerun preflight. Investigate unknown versions from the original metadata and records before retrying.

## Release security monitoring

The read-only workflow scans both images from the latest GitHub release daily at 04:41 UTC and on manual dispatch. Set repository variable MATRIX_DEPLOYED_VERSIONS to up to five space-separated release versions (for example 0.2.8 0.4.0) to include older deployments. A manual deployed input overrides this list for that run. It uses public GHCR images and has no access to the hosts. Keep the list current when deployments change. An empty list produces a latest-only coverage warning.

For read-only dependency review, dispatch Check Matrix components with `pins_only` enabled or set MATRIX_PIN_REVIEW to true for daily checks. This compares same-tag image digests, restic and Trivy releases, and Python versions and hashes including the S3 provider. Review differences manually. Failed lookups fail the review job. This job never edits pins or publishes images. Component update proposals run separately and use the release regression tests and findings policy.

New releases attach package findings alongside the CycloneDX inventories. The monitor flags newly affected package versions and paths, newly available fixes and escalations to critical. Older releases without this baseline receive a full current scan. Repeated package reports can include bundled dependencies. Review installed versions and vendor advisories before changing pins.

MATRIX_SECURITY_POLICY is a GitHub repository variable. The default critical-fix fails candidate checks for critical findings with a listed fix. Use critical to block all critical findings, fixable for all high or critical findings with a fix, or report for reporting alone. Changes against an existing release baseline are flagged separately. Review the image-reports and release-security artifacts. Scans never deploy updates.
