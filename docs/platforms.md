# Installing on a NAS or virtual machine

[Unraid](unraid.md) · [Synology](#synology) · [QNAP](#qnap) · [UGREEN](#ugreen) · [Proxmox VE](#proxmox-ve) · [Other Docker hosts](#other-docker-hosts)

Choose where to keep chat history first. A NAS can run the homeserver while a small public VPS handles calls. If both run on the NAS, give RTC its own hostname and host HTTP port. The [deployment guide](deployment.md) covers both layouts.

These are Compose installation paths for compatible hosts. The release tests exercise Linux containers. The vendor interfaces below have not been tested on physical NAS devices. Check that the host runs **Linux AMD64** containers and supports Compose v2. See [native ARM64 builds](infrastructure.md#arm64-builds) for the separate build and test workflow.

## Prepare the projects

1. Download the [release source archive](https://github.com/penalte/matrix-stack/releases/latest) and extract it. Keep the two projects from the same release. On Unraid, use the [Docker Manager templates](unraid.md#add-the-templates) instead.
2. Place each project's `compose.yaml` and `.env.example` together in a private folder on its host. Copy `.env.example` to **`.env`** for a fresh installation. Some file managers hide dotfiles. Keep an existing installation's settings.
3. Edit each `.env` before starting anything. Set the same `MATRIX_SERVER_NAME`, `MATRIX_PUBLIC_URL` and `MATRIX_RTC_URL` in both. The server name becomes part of every Matrix ID. [Choose it carefully](configuration.md#server-name-and-discovery).
4. Set `MATRIX_DATA_PATH` to a separate, persistent, absolute host directory for each service. Keep the data outside project folders that the management app may remove. Never share a data directory between roles.

| Project | Source | Example private host path | HTTP listener on one host |
|---|---|---|---|
| Homeserver | [matrix-suite](../deploy/matrix-suite) | `/srv/matrix/suite` | `127.0.0.1:8080` |
| Calls | [matrix-rtc](../deploy/matrix-rtc) | `/srv/matrix/rtc` | `127.0.0.1:8081` |

Adapt these paths to your storage volume. When both roles share a host, set `MATRIX_HTTP_PORT=8081` in RTC's `.env` only. Both containers still listen on port `8080` internally. On separate hosts both can keep their default host port.

> [!IMPORTANT]
> Both projects use `.env` for Compose variable substitution **and** as a container environment file. A pasted YAML file alone is incomplete. If the management app cannot read the adjacent file or resolve the variables, use the [Compose CLI](#other-docker-hosts) in each prepared folder. Avoid posting resolved configuration in support requests.

## Synology

Install Container Manager on a compatible DSM model. In **Project**, create `matrix-suite` using the prepared Suite directory and its existing Compose file. Check the bind mount points at your chosen shared folder, for example `/volume1/docker-data/matrix-suite`. Build and start the project. Follow [Connect the services](#connect-the-services) before creating the RTC project.

[Synology Container Manager projects](https://kb.synology.com/en-global/DSM/help/ContainerManager/docker_project)

## QNAP

In Container Station 3, open **Applications** and choose **Create**. Use `matrix-suite` as the application name. Import the Suite Compose definition only if the application has access to the matching `.env` file. Validate the YAML and check the resolved data path against the NAS shared folder. If the editor only accepts YAML, use the [CLI path](#other-docker-hosts). Start Suite first and [connect the services](#connect-the-services).

[QNAP Container Station 3 guide](https://www.qnap.com/en/how-to/tutorial/article/how-to-use-container-station-3)

## UGREEN

On a supported UGOS Pro model, install Docker from App Center. Use **Project** for the prepared Suite folder. Keep the persistent data directory separate from the project directory. Verify the environment file and mount paths, then deploy Suite and [connect the services](#connect-the-services). Preserve the data and settings before recreating a project.

[UGREEN Docker and Compose guide](https://ai.ugreen.com/blogs/knowledge/docker-docker-compose-ugreen-nas)

## Proxmox VE

Create a Linux AMD64 virtual machine with persistent storage and a network address reachable by your reverse proxy. Install [Docker Engine](https://docs.docker.com/engine/install/) and the [Compose plugin](https://docs.docker.com/compose/install/linux/) inside the guest. Use guest paths for both projects and follow the [Compose steps](#other-docker-hosts). If the VM runs RTC, allow the media ports through each relevant firewall and forward them to the guest.

## Other Docker hosts

Run these commands from the prepared **Suite** project folder. Use the same commands in the RTC folder only after copying the tokens.

```sh
docker compose version
docker compose config --quiet
docker compose up -d
docker compose ps
```

Check the service logs with `docker compose logs --tail 60`. For hosts with Docker Engine alone, see [running without Compose](deployment.md#docker-engine-without-compose).

## Connect the services

1. Check that Suite is healthy. Configure its [reverse proxy and first administrator](deployment.md#2-start-matrix-suite-on-the-homeserver-host). Loopback works for a proxy running directly on the same host. For a containerized proxy, use a shared Docker network or bind to a private address reachable by that proxy.
2. [Copy both tokens](deployment.md#3-copy-the-call-tokens) from Suite's `secrets/` directory to RTC's `secrets/` directory under the respective data paths. Preserve their names, contents and private permissions. Start RTC using the same project method on its host.
3. [Publish RTC through HTTPS](deployment.md#5-publish-the-call-service) with WebSockets. Allow `30001/tcp` and `30002/udp` on the call host and its upstream firewall. Keep the HTTP listeners private.
4. [Verify discovery, sign-in and a two-person call](deployment.md#7-verify). Test from two different networks. Before upgrading, save the project settings and [back up both services](operations.md#backup-and-recovery).
