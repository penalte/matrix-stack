# Development and release

## Repository layout

```text
.github/               CI workflow, Dependabot, issue forms and pull request template
images/
  shared/              Python modules both images use: settings, secrets, environment checks
  matrix-suite/        Dockerfile, build/ helpers and runtime/ files for the homeserver image
  matrix-rtc/          Dockerfile, build/ helpers and runtime/ files for the call image
deploy/                Compose file and .env example for each image
templates/             Unraid Docker Manager templates
templates/icons/       Template icons: SVG sources and the PNGs the templates use
tests/                 Smoke test, template check and in-container test helpers
docs/                  Documentation
docs/examples/         Commented example of every override file, written or checked by generate.py
```

Each image has the same runtime shape. `entrypoint` prepares `/run/<image>`, `configure.py` generates every service's configuration from the environment and `/data`, and supervisord starts the services. `healthcheck` covers only that image's own services.

## Build

Both Dockerfiles build from the repository root:

```sh
docker build -f images/matrix-suite/Dockerfile -t matrix-suite:local .
docker build -f images/matrix-rtc/Dockerfile -t matrix-rtc:local .
```

To run a local build with Compose, set `MATRIX_IMAGE` in the matching `deploy/<image>/.env` to the local tag.

## Test

```sh
python3 tests/check-templates.py
python3 tests/check-publish.py
bash tests/smoke.sh matrix-suite:local matrix-rtc:local
```

The smoke test needs a Linux Docker Engine and binds its test ports to loopback. It runs both containers on a private network and checks:

- that matrix-rtc refuses to start without the call tokens;
- that both images start without supervisor or Synapse configuration warnings;
- the public routes, security headers and route boundaries of both images;
- the single sign-on settings MAS accepts: the client secret, account creation without a confirmation screen, a `mas.yaml` change to the provider by its `id`, and refusal of a `mas.yaml` that leaves no way to sign in;
- MAS sign-in, and real LiveKit tokens through Synapse's forwarded endpoint and the legacy endpoint, with the public URLs unreachable from inside the containers;
- that chat keeps working and the homeserver stays healthy while matrix-rtc is stopped;
- `PUID` and `PGID` ownership and redacted previews in both images;
- that sessions, overrides, signing keys and calls survive replacing the homeserver container.

On Windows, run it from Git Bash with `MSYS_NO_PATHCONV=1` so container paths are passed unchanged.

## Continuous integration

The [Container images workflow](../.github/workflows/image.yml) runs on pushes to `main`, on pull requests and when started by hand, with read-only access. It compiles the Python files, runs ShellCheck, validates the templates, builds both images and runs the smoke test.

## Release

1. In [CHANGELOG.md](../CHANGELOG.md), rename **Unreleased** to the version and date, such as `## 0.2.1 - 2026-12-20`. Point the Compose defaults, `.env` examples, templates and documentation at the new version.
2. Run the workflow manually on `main` with **Publish** on and the version, such as `0.2.1`. The build job stops early if the changelog has no dated section for that version.
3. The publish job pushes the tested images, without rebuilding them, to `ghcr.io/<owner>/matrix-suite` and `ghcr.io/<owner>/matrix-rtc`, each tagged with the version, `latest`, the commit SHA and `edge`. It verifies both version tags before updating the commit tag, `edge` and `latest` in pairs. A matching image is reused. A different image under an existing version stops publication. Retry the failed publish job with the same tested artifact after an interruption. Registry writes are sequential. If one fails, the job attempts to restore prior tags for that pair. Check the log for rollback failures or tags that had no previous value.
4. It then creates the GitHub release `vX.Y.Z` on the tested commit, with the changelog section as its notes.

To point `latest` at another release, such as an earlier one to roll back to, run the [Move latest workflow](../.github/workflows/latest.yml) from `main` with that version.

Released images carry their version and commit in the `org.opencontainers.image.version` and `org.opencontainers.image.revision` labels.

After changing a version in either Dockerfile, build `matrix-suite:local` and run `python3 docs/examples/generate.py`. It rewrites the Synapse, MAS, Sable and PostgreSQL [setting examples](examples/) from each project's own list of settings, read from the new versions and the image. The other examples are written by hand; it checks them against each project's list for the new version, and stops if one misses a setting or keeps one the project dropped.

Before a release, also check by hand:

- sign-in from Element Web, Sable and Element X, and the OAuth callbacks of Ketesa and Element Admin with a privileged operation;
- a call between two networks, with direct media and with a forced TURN relay;
- each template in Docker Manager against the release tag, and recreating both containers to check persistence.

## Upstream components

Element component versions are based on the [ESS Community component set](https://github.com/element-hq/ess-helm/blob/26.12.4/charts/matrix-stack/values.yaml) and are updated by hand. Base images and downloads are pinned by digest or checksum. [Dependabot](../.github/dependabot.yml) proposes weekly updates to the GitHub Actions and to the Debian, Node, Rust and pnpm base images.

matrix-suite pins the [PENALTE MAS fork](https://github.com/penalte/matrix-authentication-service/blob/penalte/PENALTE.md) by version and digest. Follow the fork's release procedure first. Verify the matching source tag without a `v` prefix before changing the Dockerfile. Regenerate the examples and review the diff. Test [fresh sign-in and provider logout](configuration.md#verify-the-session-policies) with a real provider and also test with both policies disabled.

matrix-suite builds Ketesa from pinned source with [prepare-ketesa.mjs](../images/matrix-suite/build/prepare-ketesa.mjs). The patch locks configuration to the local server, loads local branding and scopes browser storage. When updating Ketesa, verify that signing out leaves Element Web data intact and that the OAuth callback returns to `/admin/`.

matrix-rtc builds `lk-jwt-service` from source with a small patch, [`patch-lk-jwt-service.py`](../images/matrix-rtc/build/patch-lk-jwt-service.py). It keeps the public WebSocket URL in tokens while room management and the homeserver's federation API use separate addresses. If an upstream release adds these settings, remove the patch and rerun the smoke test.

The persisted overrides and generated previews follow the model of [GitLab's Docker configuration](https://docs.gitlab.com/install/docker/configuration/) and [LinuxServer's SWAG](https://docs.linuxserver.io/images/docker-swag/).

## Extended verification

Manual AMD64 runs also execute `tests/e2e/browser.sh`, `tests/e2e/calls.sh`, `tests/check-media.sh`, `tests/e2e/hookshot.sh` and `tests/e2e/exporter.sh`. For local runs use the `:ci` image tags and the npm and Chromium installation steps from [the workflow](../.github/workflows/image.yml). These labs use disposable credentials, synthetic media, an S3 emulator and a local bridge. Test real networks and providers separately.

Dispatch both image workflows on the same commit with publishing disabled. Review reports and inventories for both roles on both architectures, including differences from the previous release. ARM64 remains a test artifact. The native workflow includes an AMD64 to ARM64 portable restore. Before public multi-platform tags, verify both child digests per role and rehearse paired index rollback.

Repository variables are opt-in. `MATRIX_WEEKLY_REBUILD=true` schedules a Sunday rebuild without publishing. `MATRIX_SARIF=true` enables code scanning uploads on trusted runs. `MATRIX_PROVENANCE=true` requests attestations for published digests. Check repository permissions before enabling either integration. Keep `MATRIX_DEPLOYED_VERSIONS` aligned with independently verified installations and use `MATRIX_PIN_REVIEW=true` for optional pin checks.

## Component review

Check Matrix components runs daily at 05:21 UTC and on manual dispatch from main. The read-only job compares stable release tags and flags security keywords in release notes. Upstream MAS and ESS Community are review references. Review them in the job summary. Only a PENALTE MAS release can change the fork pin. Update the ESS reference in .github/components.py after review.

For newer pins, the job resolves image digests or checksums the archive, updates the inventory, rebuilds both images and reruns the example generator, including native schema comparisons. Upstream drift or a broken customization stops the proposal. The smoke tests exercise the fork, patched RTC routing, account bootstrap and backup recovery. Inspect both Trivy reports and CycloneDX inventories in the workflow artifacts. Findings require review and do not automatically block publication.

Only a successful candidate reaches the separate write job. It creates a deterministic updates branch and attempts a draft pull request. If GitHub blocks automated PRs, use the comparison link in the job summary. An optional COMPONENT_PR_TOKEN with pull-request write access can open drafts without changing repository-wide Actions permissions. No component job merges, publishes or deploys.
