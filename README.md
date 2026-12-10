# PENALTE Matrix Suite

Run Synapse, Matrix Authentication Service (MAS), Element Web, Element Admin, MatrixRTC and PostgreSQL in one Docker container. An external reverse proxy terminates HTTPS. Users enter a single address for chat, authentication and administration. The container runs on standard Docker Engine and has a Docker Manager template for Unraid.

**Early development.** Use a fresh data directory for evaluation. This project packages upstream components independently of the official Element Server Suite distribution.

## What runs inside

| Component | Version | Role |
|---|---|---|
| [Synapse](https://github.com/element-hq/synapse) | 1.167.0 | Matrix homeserver and sync |
| [Matrix Authentication Service](https://github.com/element-hq/matrix-authentication-service) | 1.31.0 | Delegated authentication, optional Pocket ID/OIDC |
| [Element Web](https://github.com/element-hq/element-web) | 1.12.36 | Browser client and in-app calling |
| [Element Admin](https://github.com/element-hq/element-admin) | 0.1.21 | Administration at `/admin/` |
| [LiveKit](https://github.com/livekit/livekit) and [lk-jwt-service](https://github.com/element-hq/lk-jwt-service) | 1.14.0 and 0.11.0 | MatrixRTC signaling, authorization and media |
| [PostgreSQL](https://www.postgresql.org/) | 17 | Separate Synapse and MAS databases in one instance |

Version selections follow the [ESS Community 26.12.2 component set](https://github.com/element-hq/ess-helm/blob/26.12.2/charts/matrix-stack/values.yaml). Element Admin is built with a subpath patch for its assets, router and OAuth callback.

## Docker Compose

Set a DNS name, an HTTPS origin, and a data path. Point your reverse proxy at the published HTTP port.

```sh
cp .env.example .env
# Set MATRIX_SERVER_NAME and MATRIX_PUBLIC_URL in .env.
docker compose up -d --build
docker compose logs -f matrix
```

By default the HTTP port binds to the host loopback address. Use a LAN address if your proxy reaches the container from another host or a separate Docker network. On a shared Docker network, the proxy can instead forward to the container at port `8080`. Keep that HTTP port reachable only from the proxy or a trusted network. For local checks, `MATRIX_SERVER_NAME=localhost` and `MATRIX_PUBLIC_URL=http://localhost:8080` are supported.

## Docker Engine

The same image can be built and started without Compose.

```sh
docker build -t matrix-suite:local .
docker volume create matrix-suite-data
docker run -d --name matrix-suite --restart unless-stopped --stop-timeout 60 \
  -e MATRIX_SERVER_NAME=matrix.example.org \
  -e MATRIX_PUBLIC_URL=https://matrix.example.org \
  -p 127.0.0.1:8080:8080/tcp -p 30001:30001/tcp -p 30002:30002/udp \
  -v matrix-suite-data:/data matrix-suite:local
```

## Unraid Docker Manager

The [Matrix Suite template](templates/matrix-suite.xml) uses Unraid's version 2 XML format. It defines a persistent `/data` mount, the HTTP port and separate LiveKit TCP and UDP port mappings. See [the Unraid installation guide](docs/unraid.md) for installing the template and using a private image or a local build. The template is distributed through this repository for manual installation. [Unraid template format](https://ca.unraid.net/submit/help/repository-xml)

## Reverse proxy and calling

Forward the entire HTTPS origin to port `8080/tcp` and enable WebSocket proxying. Matrix Suite routes `/_matrix/`, `/.well-known/matrix/`, `/auth/`, `/admin/` and `/livekit/` internally. Use identical public and container ports for LiveKit media, `30001/tcp` and `30002/udp`. Route media to the host through your firewall or NAT. An HTTP reverse proxy carries the signaling connection only. If ICE advertises the wrong address, set `MATRIX_RTC_NODE_IP` to an address reachable by clients. [LiveKit firewall requirements](https://docs.livekit.io/transport/self-hosting/ports-firewall/)

Set `MATRIX_PROXY_CIDR` to the trusted upstream proxy address or CIDR if Matrix Suite should use its `X-Forwarded-For` header. Configure the upstream to supply an accurate client IP. For an NPM proxy host, enable Websockets Support, disable proxy caching, and use an HTTPS certificate for the configured public URL.

Synapse and the web apps share the browser origin in this layout. Restrict `/admin/`, `/_synapse/admin/` and `/auth/api/admin/` to your management network at the proxy if the console is private. MAS and Synapse also enforce the authenticated user's permissions. [Synapse guidance on user-supplied media](https://element-hq.github.io/synapse/latest/setup/security.html#content-repository)

## Authentication and coturn

- **Local users.** Public registration is disabled by default. For interactive user creation, run `docker exec -it matrix-suite mas-cli manage register-user --config /run/matrix-suite/mas.json`. Add `--admin` for an administrator.
- **Pocket ID.** Set `MATRIX_OIDC_ISSUER` to the provider's exact issuer and `MATRIX_OIDC_CLIENT_ID` to a confidential client ID. Put its client secret in `/data/secrets/oidc` before restart. Register the callback `https://<matrix-host>/auth/upstream/callback/01KF5QNHKZBS6DVJN4WQMX68AG` in the provider. The provider needs the standard `openid profile email` claims.
- **External coturn.** Set `MATRIX_TURN_HOST` and one or both of `MATRIX_TURN_UDP_PORT` and `MATRIX_TURN_TLS_PORT`. Put the TURN REST shared secret in `/data/secrets/turn` before restart. The runtime configures both LiveKit and Synapse from that file. Keep the coturn relay range reachable on the TURN host. [LiveKit external TURN](https://github.com/livekit/livekit/blob/v1.14.0/config-sample.yaml#L104-L129)

## Data and first release

The container creates editable service overrides under `/data/config/`. This is the `config/` folder inside the host directory mapped to `/data`. Inspect the generated settings in `config/effective/` and apply changes by editing the matching override and restarting the container. See [configuration files and precedence](docs/configuration.md).

Back up the complete `/data` volume while the container is stopped. It contains PostgreSQL, the Matrix signing key, authentication keys and media. Keep that backup private and test a restore to a fresh volume. Recreating the container with the same volume preserves identity and data. For an upgrade, retain a matching backup and record the previous image tag.

The smoke check starts a fresh container, checks the public routes, signs in to Matrix through MAS, then verifies that the session and signing keys survive container replacement. Before a production rollout, verify login from Element X and Element Web, moderator access from Element Admin, encrypted media, and a two-way call including a forced TURN relay. See [development and release checks](docs/development.md).

## License

Project files are available under [AGPL-3.0-only](LICENSE). Upstream components retain their own licenses.
