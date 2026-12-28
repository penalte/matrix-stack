# Maintenance in 0.3.1

## Check an upgrade

Use the trusted candidate image on each Docker host. From the repository root, run these commands on the corresponding hosts. For a local build substitute its actual tag.

```sh
python3 deploy/preflight.py matrix-suite ghcr.io/penalte/matrix-suite:0.3.1
python3 deploy/preflight.py matrix-rtc ghcr.io/penalte/matrix-rtc:0.3.1
```

The Python helper reads the existing container's Matrix environment and mount locations. It supplies credentials to the candidate through Docker's environment and mounts the source read-only. Only use images you trust with this data. It requires a single /data mount without nested mounts. For an installation using a Docker-compatible environment file you can also run the candidate directly.

```sh
docker run --rm --network none --tmpfs /data --tmpfs /run \
  --mount type=bind,source=/srv/matrix-suite,target=/source,readonly \
  --env-file /srv/matrix-suite.env --entrypoint matrixctl \
  ghcr.io/penalte/matrix-suite:0.3.1 preflight
```

Substitute the RTC image and its own settings on the call host. Include a read-only /backup mount when scheduling is enabled. Use absolute paths. Preflight refuses a writable /source or a nonempty or non-tmpfs /data. The candidate copies settings, credentials, signing material, custom templates and identity markers to memory. It checks PostgreSQL major 17, regenerates configuration, compares previews and invokes nginx and the relevant native Synapse, MAS or LiveKit checks. It does not start PostgreSQL, run migrations, restart containers or contact the identity provider. Allow memory for the copied files. Symlinks and special files in copied trees are rejected. External custom mounts need separate validation.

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

Add a separate, private, writable /backup mount on each host. Each role should have its own backup location outside the data tree. Nested directories would recursively include the backup itself. Supply MATRIX_BACKUP_TIME=03:15 for daily backups at 03:15 UTC. MATRIX_BACKUP_KEEP defaults to 7, with a range of 1–365. Leave the time blank to disable scheduling. Supervisor starts the scheduler only when enabled. It waits for healthy services, catches up after the configured time on the same UTC day and retries failures after 15 minutes. Check container logs for the verified destination.

```sh
docker exec matrix-suite matrixctl backup rotate
docker exec matrix-rtc matrixctl backup rotate
```

These commands trigger the same rotation immediately, even without a schedule. Each verified timestamped directory under /backup/scheduled-matrix-suite or /backup/scheduled-matrix-rtc counts toward retention and satisfies that day's schedule. Rotation removes older managed directories only after verification. Plain matrixctl backup remains a separate one-off backup. Keep enough space for a new full archive, the retained copies and temporary PostgreSQL files. Check for abandoned temporary directories after a forced stop.

For recovery, mount one timestamped directory directly as /backup:ro, and follow the [restore instructions](operations.md#backup-and-recovery) with the matching original image. Save the environment and external mounts separately. Test restores and keep protected off-host copies.

## MAS invitations

```sh
docker exec matrix-suite matrixctl tokens create --usage-limit 1 --expires-in 86400
docker exec -it matrix-suite matrixctl tokens list
docker exec -it matrix-suite matrixctl tokens revoke TOKEN_ID
```

Issuance uses the native MAS CLI. Defaults are one use and 24 hours. Treat the printed invitation as a secret. List and revoke prompt for an existing MAS Admin API access token with the urn:mas:admin scope. For automation use stdin. The list prints IDs, validity, usage and expiry without exposing existing codes. Revoke uses the ID, not the invitation code.

Issuing an invitation does not enable registration or change OIDC policy. Review the MAS account and provider registration settings separately before inviting people.

## Release security monitoring

The read-only Monitor released packages workflow runs daily at 04:41 UTC or on request. Trivy rescans both latest GitHub release CycloneDX inventories with current advisory data. The summary lists fixable IDs and flags new high or critical IDs compared with all IDs in each published inventory. New IDs fail the job for review. Existing IDs with changed severity alone do not trigger this alert. See the release-security artifact for full reports. This does not rebuild images or deploy updates.
