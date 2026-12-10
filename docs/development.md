# Development and release

Build the image locally with `docker build -t matrix-suite:local .`. Run `bash tests/smoke.sh matrix-suite:local` from a machine with a Linux Docker Engine. The check creates its own volume and binds its test HTTP port to loopback.

The GitHub workflow builds the image and runs the same check. A manually dispatched workflow can publish the tested build to GHCR. Set the Unraid template's repository tag to a build you can pull. Image and repository visibility are managed in GitHub.

Before tagging a release, verify authenticated Element Web and Element X sessions, Element Admin's OAuth callback and a privileged operation, and calls across separate networks using direct and relayed media. Validate the XML in Unraid Docker Manager against the same image tag and recreate the container to check persistence.

GitLab's Docker package informed the persisted configuration and runtime reconfigure workflow. LinuxServer's SWAG package informed the use of editable overrides alongside image defaults. Matrix Suite tests that an existing override, account session, and signing key survive replacing the container. [GitLab Docker configuration](https://docs.gitlab.com/install/docker/configuration/) · [LinuxServer SWAG configuration](https://docs.linuxserver.io/images/docker-swag/)
