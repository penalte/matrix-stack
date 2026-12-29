# Operating Matrix Suite and Matrix RTC

See [maintenance](maintenance.md) for preflight, template checks, invitations, monitoring, statistics, public diagnostics and automatic backups.

Run commands as the container operator. They use the generated configuration in the running container. To apply changed files restart the container. Recreate it for new environment values. Check active calls before restarting RTC.

```sh
docker exec matrix-suite matrixctl status
docker exec matrix-suite matrixctl doctor
docker exec matrix-suite matrixctl config check
docker exec matrix-suite matrixctl users list
docker exec -it matrix-suite matrixctl admin create
docker exec matrix-suite matrixctl bridges list
docker exec matrix-rtc matrixctl doctor
docker exec matrix-rtc matrixctl calls
```

Both images support status, doctor, config check, backup, backup verify and restore. Status runs the Docker health probe. Doctor also checks native configuration and reports application service IDs or room and participant counts. These local checks cannot verify public TLS, an upstream IdP or media connectivity. Test those separately.

## Administrators

On a fresh password-enabled installation only, set MATRIX_ADMIN_USERNAME to a lowercase local username before starting. The container generates a private random password, waits for Synapse and MAS, checks the users table is empty, then calls MAS register-user. Health stays pending until registration succeeds. An existing installation ignores the selector. No username lookup ever grants privileges to an existing account.

Read the root-only /data/secrets/initial-admin-password privately, sign in, change the password and delete the file. The native CLI receives the generated password as a short-lived process argument. Keep host and container process inspection restricted. Avoid collecting process lists or backing up the initial password. If interrupted, retain .initial-admin-pending and restart with the same username. If MAS already committed the account, inspect it before removing the pending marker and restarting.

For existing installations or OIDC-only setups, use the interactive admin create command. Supply a new username and, for OIDC, the correct provider ID and immutable subject when prompted. Keep local passwords disabled if that is your policy. Existing users require separate, deliberate MAS administration.

## Bridges

Install and operate each bridge separately. Place its trusted Synapse registration in /data/appservices/name.yaml, owned by root with mode 0600. The directory is private to root. Each file needs id, as_token, hs_token, sender_localpart, namespaces and url (which can be null). Protect these credentials. Review exclusive namespaces, tokens and target URLs before granting access.

Restart matrix-suite and run matrixctl bridges list. Synapse validates registrations with its own permissions. The generated list retains manual app_service_config_files and the RTC registration. Avoid registering the same service twice. Remove a file and restart to unregister it. This leaves bridge accounts, rooms and data intact.

## Backup and recovery

For external databases, portable exports, standalone Synapse imports, encrypted off-host copies and rollback points use the [infrastructure guide](infrastructure.md). The physical PostgreSQL backup description below applies to bundled installations. External PostgreSQL uses logical backups.

Mount a separate private host directory at /backup on each container before starting it. Use a fresh directory per backup. Allow space for an uncompressed archive, plus a temporary PostgreSQL cluster in the suite container's /tmp. Keep the two backup sets together and store the matching image digests, environment, Compose or Unraid settings and any external mounts separately. Restrict access and encrypt backups off-host.

```sh
docker exec matrix-suite matrixctl backup
docker exec matrix-suite matrixctl backup verify
docker exec matrix-rtc matrixctl backup
docker exec matrix-rtc matrixctl backup verify
```

Each archive includes all files under /data, including hidden files, media, private keys, registrations and overrides. The suite substitutes a PostgreSQL 17 online physical backup with streamed WAL and runs pg_verifybackup. File copies outside PostgreSQL are sequential. Avoid changing settings or pruning media during the copy. Use [stopped-container backups](deployment.md) when you need both volumes frozen at once. Links and special files are rejected. A failure can leave an incomplete archive. Use a fresh destination and verify both sets before relying on them.

Restore only trusted archives. The JSON sidecar records the version, role, time and SHA-256 checksum. It detects corruption and cannot authenticate the source. Stop the affected services and use the original image, matching sidecar and a **new empty volume** on each host. For example, on the suite host run

```sh
docker run --rm --entrypoint matrixctl \
  -v /srv/backups/suite:/backup:ro -v /srv/recovery/suite:/data \
  ghcr.io/penalte/matrix-suite:0.4.2 restore
```

On the RTC host run

```sh
docker run --rm --entrypoint matrixctl \
  -v /srv/backups/rtc:/backup:ro -v /srv/recovery/rtc:/data \
  ghcr.io/penalte/matrix-rtc:0.4.2 restore
```

Restore refuses a running service container or populated destination. Discard incomplete recovery volumes after a failure. Point each deployment at its recovered directory with the original settings. Start Suite then RTC, run doctor on both, check existing sessions and media, and make a test call before retiring the originals.
