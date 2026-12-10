# Install on Unraid

Matrix Suite runs in Unraid's standard Docker Manager. The [template](../templates/matrix-suite.xml) uses the same environment variables and ports as [Docker Compose](../compose.yaml).

1. Copy the XML to `/boot/config/plugins/dockerMan/templates-user/my-matrix-suite.xml` on Unraid. Use a downloaded copy when the GitHub repository is private.
2. In **Docker → Add Container**, select the Matrix Suite template. Set the **Repository** field to your available image tag. For a private GHCR tag, authenticate the Unraid Docker client with a GitHub token that can read the package. For an image built on Unraid, use the local tag, such as `matrix-suite:local`.
3. Use a new appdata path on local storage and map it to `/data`. Set **Matrix server name** to your Matrix ID domain and **Public URL** to its HTTPS URL. If `8080/tcp` is already taken on Unraid, choose another host HTTP port and use it in NPM. After first boot, edit service overrides under the appdata directory's [`config/` folder](configuration.md).
4. Keep the media mappings at `30001/tcp` and `30002/udp`. Apply the template and check the container log and health status. Configure NPM to forward the hostname and WebSockets to the host HTTP port. Set up any optional [authentication and TURN settings](../README.md#authentication-and-coturn).

For a local build on another machine, transfer the image with `docker save` and `docker load`. If Docker Manager requires a registry pull for your deployment, use an accessible registry tag or start the local image with the [Docker Engine command](../README.md#docker-engine).

Community Applications catalog submission is a separate publishing step. The [official Unraid repository format](https://ca.unraid.net/submit/help/repository-xml) and [submission portal](https://ca.unraid.net/submit) describe that process.
