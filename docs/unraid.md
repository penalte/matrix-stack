# Install on Unraid

Matrix Suite runs in Unraid's standard Docker Manager. The [template](../templates/matrix-suite.xml) uses the same environment variables and ports as [Docker Compose](../compose.yaml).

1. Copy the XML to `/boot/config/plugins/dockerMan/templates-user/my-matrix-suite.xml` on Unraid. Use a downloaded copy when the GitHub repository is private.
2. In **Docker → Add Container**, select the Matrix Suite template. The default repository is `ghcr.io/penalte/matrix-suite:0.1.0`. For the private GHCR image, run `docker login ghcr.io --username YOUR_GITHUB_LOGIN` on Unraid and enter a GitHub classic personal access token with `read:packages` when prompted. For an image built on Unraid, use the local tag, such as `matrix-suite:local`. [GitHub registry authentication](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry#authenticating-to-the-container-registry)
3. Use a new appdata path on a local Unraid pool and map it to `/data`. Set **Matrix server name** to your Matrix ID domain and **Public URL** to its HTTPS URL. If `8080/tcp` is already taken on Unraid, choose another host HTTP port and use it in NPM. After first boot, edit service overrides under the appdata directory's [`config/` folder](configuration.md). [Unraid appdata storage](https://docs.unraid.net/unraid-os/using-unraid-to/manage-storage/cache-pools/)
4. Keep the media mappings at `30001/tcp` and `30002/udp`. Apply the template and check the container log and health status. Configure NPM to forward the hostname and WebSockets to the host HTTP port, then set the [trusted proxy address](configuration.md#reverse-proxy-address-and-federation). Set up any optional [authentication and TURN settings](../README.md#authentication-and-coturn).

The template's extra parameters set a 60-second stop timeout and the `unless-stopped` restart policy. If a service exhausts its startup retries, Matrix Suite stops the container so Docker can restart the whole stack. Keep both parameters if you customize the template.

For a local build on another machine, transfer the image with `docker save` and `docker load`. If Docker Manager requires a registry pull for your deployment, use an accessible registry tag or start the local image with the [Docker Engine command](../README.md#docker-engine).

## User and group IDs

The template sets `PUID=99` and `PGID=100`, Unraid's usual `nobody:users` mapping. Matrix Suite applies them to the editable files under `/data/config/`. They control file ownership, while PostgreSQL and Synapse run under separate service accounts. Docker's initial user stays at the image default so the startup process can prepare the volume and drop privileges for each service. Keep privileged mode off. [Unraid container settings](https://docs.unraid.net/unraid-os/using-unraid-to/run-docker-containers/managing-and-customizing-containers/)

Share editable appdata only with trusted administrators. PostgreSQL data, Synapse media and its signing key, runtime secrets, and administrator-only proxy overrides keep their own permissions. Avoid recursive permission resets on this appdata directory so those ownership and mode requirements are preserved.

Community Applications catalog submission is a separate publishing step. The [official Unraid repository format](https://ca.unraid.net/submit/help/repository-xml) and [submission portal](https://ca.unraid.net/submit) describe that process.
