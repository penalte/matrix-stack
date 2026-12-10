# Development and release

Build the image locally with `docker build -t matrix-suite:local .`. Run `bash tests/smoke.sh matrix-suite:local` from a machine with a Linux Docker Engine. The check creates its own volume and binds its test HTTP port to loopback.

The GitHub workflow builds and verifies the image with read-only repository access. On a manual publish run, a separate job uploads the same verified image to GHCR. It publishes the commit tag and `edge`. Supply a new `X.Y.Z` value to publish a release tag, then point the Docker and Unraid defaults at that version. A published version tag cannot be reused by the workflow.

The Dockerfile builds the pinned `lk-jwt-service` source with a small patch in `image/patch-rtc.py`. It keeps the public signaling URL and uses separate loopback URLs for RoomService calls and the local federation API. If an upstream release provides these settings, remove the patch after rerunning both token tests.

Before tagging a release, verify authenticated Element Web and Element X sessions, Element Admin's OAuth callback and a privileged operation, and calls across separate networks using direct and relayed media. Validate the XML in Unraid Docker Manager against the same image tag and recreate the container to check persistence.

GitLab's Docker package informed the persisted configuration and runtime reconfigure workflow. LinuxServer's SWAG package informed the use of editable overrides alongside image defaults. Matrix Suite tests that an existing override, account session, and signing key survive replacing the container. [GitLab Docker configuration](https://docs.gitlab.com/install/docker/configuration/) · [LinuxServer SWAG configuration](https://docs.linuxserver.io/images/docker-swag/)
