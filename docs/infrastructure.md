# Optional infrastructure

See the [0.5.0 operator guide](0.5.0.md) for external database identity checks, private relay peers, monitoring and the optional Hookshot profile.

A normal upgrade retains bundled PostgreSQL, local media and the current relay selection. No new ports are published by the base Compose files. There is no default media deletion, remote storage or upload schedule. The images include the storage provider and restic binaries. Neither needs another permanent service in the stack.

Use a separate test installation before enabling a new backend. Keep the current volumes, immutable image references, original environment and a tested backup. Never run two live copies of the same Matrix identity.

## Media storage and retention

| Suite variable | Default | Effect |
|---|---|---|
| MATRIX_S3_BUCKET | Empty | Add a private S3 storage provider for new local uploads |
| MATRIX_S3_REGION | us-east-1 | Region for the media bucket |
| MATRIX_S3_ENDPOINT | Empty | HTTPS origin for S3-compatible services, otherwise the AWS endpoint |
| MATRIX_MEDIA_LOCAL_DAYS | Empty | Delete inactive local media after this many days |
| MATRIX_MEDIA_REMOTE_DAYS | Empty | Expire inactive cached remote media after this many days |

Set the bucket only after placing the two credentials in separate root-only files under /data/secrets named s3-access-key and s3-secret-key. Use a private bucket dedicated to this server. Confirm the Synapse service trusts the endpoint certificate. Do not reuse the backup repository credentials.

The [Synapse S3 provider](https://github.com/matrix-org/synapse-s3-storage-provider) writes local uploads synchronously to the bucket and retains the local copy. An unavailable bucket can fail uploads. Existing media stays where it is. Use the packaged s3_media_upload utility's help and the provider documentation for a planned backfill. Verify retrieval before removing any local files or disabling the provider. Back up the bucket independently. Local snapshots do not enumerate objects stored only in S3.

Choose positive integer lifetimes only after a recovery test. Synapse retention is destructive and can leave older messages without accessible attachments. It is independent of bucket lifecycle rules and restic retention. To stop future cleanup, clear both selectors and remove any explicit media_retention policy. The native synapse.yaml provider list and retention overrides take precedence.

## LiveKit TURN

The RTC selector MATRIX_EMBEDDED_TURN defaults to off. This relay serves MatrixRTC using LiveKit credentials. The Suite selector MATRIX_TURN_HOST remains independent for legacy calls. Keep an existing external relay until a real call has succeeded from a restricted network.

| Mode | Additional listener | RTC Compose overlay |
|---|---|---|
| udp | 3478/UDP | compose.turn-udp.yaml |
| tls | 5349/TCP | compose.turn-tls.yaml |
| both | Both listeners | compose.turn-both.yaml |

Each overlay also maps 31000–31100/UDP for relay allocations. Use one overlay. Forward the same ports on the RTC host as needed for your network. Keep the existing 30001/TCP and 30002/UDP media ports. Do not put TURN behind an HTTP proxy. TLS uses the hostname of MATRIX_RTC_URL. Supply the matching PEM full chain and unencrypted private key as /data/secrets/turn.crt and /data/secrets/turn.key. Keep them private and restart RTC after renewal.

Clear MATRIX_TURN_HOST on RTC and remove manually configured rtc.turn_servers if switching. Check matrixctl calls before maintenance. For example, on the RTC host use

```sh
docker compose -f compose.yaml -f compose.turn-both.yaml config --quiet
docker compose -f compose.yaml -f compose.turn-both.yaml up -d
```

Check LiveKit startup, client ICE candidate selection and bidirectional media. A successful JWT or TLS test alone cannot verify relay connectivity. Restore the original environment and port mappings to revert.

## External PostgreSQL

Use PostgreSQL 17 with two dedicated databases, synapse and mas, owned by login roles of the same names. Both databases must use UTF8 with LC_COLLATE=C and LC_CTYPE=C. Provision them outside Suite. Use separate passwords and grant only the needed database ownership. Start with empty databases and an empty volume, or use the portable import below.

- MATRIX_DB_HOST selects an external DNS name or IPv4 address. Leave blank for bundled PostgreSQL.
- MATRIX_DB_PORT defaults to 5432. MATRIX_DB_SSLMODE defaults to verify-full. The disable option is for isolated test networks only.
- Store passwords in /data/secrets/synapse-db and /data/secrets/mas-db. Store the trusted CA bundle in /data/secrets/db-ca.crt. Use root-owned files with mode 0600. The host must match the server certificate.

Suite checks connectivity, version and locale, disables the supervised local PostgreSQL program and records the external endpoint. Do not run a separate PostgreSQL program in a custom supervisor override. The external server manages its own postgresql.conf. Remove conflicting database connection overrides. Existing volumes refuse a switch between backends or a changed external endpoint. Do not remove the marker to bypass the migration. Keep independent database backups and include external credentials and CA renewal in your operating procedures.

## Portable migration and recovery

For a Suite installation use the same release at both ends. On the source mount a new private /backup directory and run

```sh
docker exec matrix-suite matrixctl migrate export
docker exec matrix-suite matrixctl backup verify
```

This creates custom-format pg_dump files for both databases in a checksummed archive with the Suite files. The source remains available. The two dumps and the media copy are sequential. Quiesce writes and federation for a final cutover and keep the original installation stopped before starting the replacement. For strict consistency keep a separate coordinated offline backup. Exported files contain sensitive material.

For a **new empty local volume** run

```sh
docker run --rm --network none --entrypoint matrixctl \
  -v /srv/export:/backup:ro -v /srv/new-suite:/data \
  -e MATRIX_SERVER_NAME=chat.example.org \
  ghcr.io/penalte/matrix-suite:0.5.0 migrate import
```

For a **new external destination**, use a network that can reach PostgreSQL and supply the target credentials separately.

```sh
docker run --rm --entrypoint matrixctl \
  -v /srv/export:/backup:ro -v /srv/new-suite:/data \
  -v /srv/new-db-credentials:/credentials:ro \
  -e MATRIX_SERVER_NAME=chat.example.org -e MATRIX_DB_HOST=database.example.org \
  ghcr.io/penalte/matrix-suite:0.5.0 migrate import
```

The credentials directory uses the same three filenames as the external database secrets. Without overrides, imported credentials are reused. The destination must be empty. A failed operation may have restored one of the databases. Discard the incomplete destination and retry with fresh targets. The importer refuses to resume a partial installation.

External deployments automatically use logical backups even for matrixctl backup and scheduled rotation. Restore them with the same server name and explicit destination settings. Omitting MATRIX_DB_HOST stages logical recovery into bundled PostgreSQL. Normal bundled backups remain physical. Use a portable export for architecture or backend changes. Keep the original application settings and shared RTC tokens.

## Import a standalone Synapse server

This importer targets a compatible PostgreSQL-backed Synapse installation with built-in password authentication and no existing MAS deployment. Use an offline copy. SQLite, peppered passwords, custom authentication providers and unusual signing key arrangements require separate migration planning. Never use an untrusted SQL dump.

Prepare a read-only directory containing the resolved homeserver.yaml with its original server_name and macaroon_secret_key, the original signing.key, the entire media/ directory and synapse.dump created with pg_dump -Fc --no-owner --no-acl. Stop the original homeserver for the final export. Run against an empty Suite directory.

```sh
docker run --rm --network none --entrypoint matrixctl \
  -v /srv/legacy-copy:/legacy:ro -v /srv/new-suite:/data \
  -e MATRIX_SERVER_NAME=chat.example.org -e MATRIX_PUBLIC_URL=https://chat.example.org \
  ghcr.io/penalte/matrix-suite:0.5.0 migrate synapse
```

For a rehearsal, use a separate empty scratch directory for /data and append `--dry-run` to the command. This restores the copied data into scratch storage and runs the native MAS migration in dry-run mode. Allow enough space for a full copy. The scratch volume remains marked incomplete and cannot start as a server. Discard it and use another empty destination for the real import.

A native check reporting warnings (exit 11) permits rehearsal but blocks a real import by default. Review the warnings before choosing `migrate synapse --accept-warnings` on a fresh copy. Errors still block both modes.

The importer restores the copied database locally, runs MAS database migrations, then invokes native syn2mas check and migrate. It preserves legacy bcrypt passwords and configures Argon2id for new passwords. It does not import arbitrary modules, public routes, policies or IdP mappings. Reconcile those manually in the new override files before exposing the service. Check sign-in, existing rooms, media, keys and administration. Keep the old deployment intact until acceptance.

## Encrypted off-host backups

Mount a private directory read-only at /offsite, completely outside /data and /backup. Keep a second copy of the repository password in an independent password manager. The implementation uses [restic](https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html) and does not send anything until explicitly requested. Use separate repositories per deployment.

| Root-owned file, mode 0600 | Contents |
|---|---|
| repository | s3:https://storage.example.org/bucket/prefix, rest:https://backup.example.org/path or /repository on a separate mounted filesystem |
| password | Strong unique restic encryption password |
| access-key, secret-key | S3 credentials, only for S3 repositories |
| region | Optional AWS region |
| ca.crt | Optional custom CA |

For a mounted repository add its dedicated mount at /repository. Do not overlap the repository, backup and data directories. Prefer HTTPS S3 with independent credentials. On each host substitute the matching container name and use init only once for a new repository.

```sh
docker exec matrix-suite matrixctl offsite init
docker exec matrix-suite matrixctl backup
docker exec matrix-suite matrixctl offsite push
docker exec matrix-suite matrixctl offsite list
docker exec matrix-suite matrixctl offsite check
```

Manual push uses the verified one-off archive at /backup. Set MATRIX_OFFSITE=true to upload newly rotated archives after local verification. Configure MATRIX_BACKUP_TIME for a daily schedule. Failed uploads leave marked local copies for retry while the scheduler runs. Monitor free space and resolve pending uploads before upgrading. Remote snapshots are retained independently. The stack never prunes the remote repository.

Fetch an ID from the matching repository using the original version into an empty directory.

```sh
docker run --rm --entrypoint matrixctl -v /srv/offsite:/offsite:ro \
  -v /srv/fetched:/backup ghcr.io/penalte/matrix-suite:0.5.0 offsite fetch SNAPSHOT_ID
```

The command verifies restored files and the archive checksum. Follow the [restore guide](operations.md#backup-and-recovery) with the recovered pair. Keep external storage, original settings, backup credentials and rollback records separately.

## Stage a rollback

Use Python 3.11+ on the Docker host. Capture before upgrading. Supply a private copy of a verified archive directory, outside the rotating set. Save the original Compose or Unraid settings separately. For local builds also save the image with docker save.

```sh
python3 deploy/rollback.py matrix-suite /srv/rollback/suite capture matrix-suite
python3 deploy/rollback.py matrix-rtc /srv/rollback/rtc capture matrix-rtc
```

After a failed upgrade, stage the old data into new empty directories. For logical recovery supply --server-name and plan for a local PostgreSQL copy.

```sh
python3 deploy/rollback.py matrix-suite /srv/rollback/suite stage /srv/recovery/suite
python3 deploy/rollback.py matrix-rtc /srv/rollback/rtc stage /srv/recovery/rtc
```

The tool checks the saved manifest, looks up the original image by ID or digest and restores offline. It cannot prove a supplied backup came from that container. Keep records with the correct server and trust only your own backups. Stop the current services before switching volumes and image references. Never attach an old image to a database already migrated by a newer release. Changes after the rollback point are absent from recovered copies.

## Offline external export

For an external PostgreSQL migration, stop Suite cleanly and keep all other writers and maintenance jobs off the two dedicated databases and media storage until the export completes. Supply the original database settings. Use a fresh private backup directory. On the database network run

```sh
docker run --rm --network matrix-private --entrypoint matrixctl \
  --env-file /srv/matrix-suite/.env -v /srv/matrix-data:/data:ro \
  -v /srv/export:/backup ghcr.io/penalte/matrix-suite:0.5.0 migrate offline
```

This checks database identifiers, connected clients and write counters around the portable export, then verifies the archive. Discard a failed export and retry in an empty location. PostgreSQL statistics can lag. Separate dumps do not provide a single atomic snapshot across databases or S3. Enforce the maintenance window externally and back up object storage separately. Follow the normal portable import procedure on empty destinations.

External startup records both database OIDs on the data volume. These are additional checks against accidental database replacement at the same address. They are not globally unique. A legitimate database recreation may change them. Verify the destination and use the portable migration procedure instead of removing the guard.

## ARM64 builds

On a native ARM64 Linux Docker host run bash deploy/build-arm64.sh or dispatch the optional ARM64 workflow. It resolves the PENALTE MAS source revision from the pinned image, compiles the fork locally and runs the same smoke and encrypted recovery tests. The workflow produces a Docker archive for seven days. Load it with docker load and set MATRIX_IMAGE to matrix-suite:arm64 or matrix-rtc:arm64. The main release workflow continues to publish AMD64 tags. Keep the two image versions matched.
