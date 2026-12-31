# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Matrix Suite: Synapse, Matrix Authentication Service, Element Web, Sable, Ketesa, Element Admin
# and PostgreSQL. Build from the repository root:
#   docker build -f images/matrix-suite/Dockerfile -t matrix-suite:local .

FROM ghcr.io/penalte/matrix-authentication-service:1.31.1-penalte.1@sha256:a38bd1d7defe94aa93e0ef9ce2998590ec898e7181476fd1a94a499fef598196 AS mas
FROM oci.element.io/element-web:v1.12.38@sha256:12705b22eedb9345ea42b882e6296730b4c335e4dc02b7831ca2abeb79a9b99f AS web

FROM node:26-trixie@sha256:92161bd46fb90ae229ff170d73c37f231bb152f52d2264b72b8ac5d00c760f21 AS sable
ADD --checksum=sha256:699a360509615ba594490aa57c17c748fbc09e7584ec6c80321515fb4d7b540a https://git.sable.moe/SableClient/sable-next/releases/download/v26.12.5/sable-26.12.5-web.tar.gz /tmp/sable.tar.gz
WORKDIR /app
RUN tar -xzf /tmp/sable.tar.gz && test -s index.html && test -s config.json \
    && sed -e 's/^header /add_header /' -e 's/$/ always;/' csp.caddy > /sable-csp.conf \
    && grep -q '^add_header Content-Security-Policy ' /sable-csp.conf

FROM ghcr.io/pnpm/pnpm:12@sha256:e995993dd0438c025b50b4aa23206755956c391793a3ee3ad84afe34e843a881 AS pnpm
FROM node:26-trixie@sha256:92161bd46fb90ae229ff170d73c37f231bb152f52d2264b72b8ac5d00c760f21 AS admin
COPY --from=pnpm /opt/pnpm /opt/pnpm
ENV PATH="/opt/pnpm:${PATH}"
WORKDIR /app
ADD --checksum=sha256:c2ba112b8b93a19e7e978a0fea3d121ac96cfd1984ddf6d9a6dc14465ef9e91f https://codeload.github.com/element-hq/element-admin/tar.gz/refs/tags/v0.1.22 /tmp/element-admin.tar.gz
COPY images/matrix-suite/build/prepare-admin.mjs /tmp/prepare-admin.mjs
RUN tar -xzf /tmp/element-admin.tar.gz --strip-components=1 \
    && node /tmp/prepare-admin.mjs \
    && pnpm install --frozen-lockfile \
    && pnpm run build

FROM node:26-trixie@sha256:92161bd46fb90ae229ff170d73c37f231bb152f52d2264b72b8ac5d00c760f21 AS ketesa
WORKDIR /app
ADD --checksum=sha256:cf504c577541441dfe18917132e7eafb240da4f318d4c4c5873748b36b41708c https://codeload.github.com/etkecc/ketesa/tar.gz/refs/tags/v1.6.0 /tmp/ketesa.tar.gz
RUN tar -xzf /tmp/ketesa.tar.gz --strip-components=1 \
    && npm install -g yarn@1.22.22 --force \
    && yarn install --frozen-lockfile --network-timeout 120000
COPY images/matrix-suite/build/prepare-ketesa.mjs /tmp/prepare-ketesa.mjs
RUN node /tmp/prepare-ketesa.mjs && KETESA_VERSION=v1.6.0 yarn build --base=/admin/

FROM oci.element.io/synapse:v1.167.1@sha256:7349ce7195d8154b9aa1ba683cbae695d94b8eae172819bd3b372b94f2eb0550
# CI passes the release version and commit. Local builds keep these defaults.
ARG VERSION=dev
ARG REVISION=unknown
LABEL org.opencontainers.image.title="PENALTE Matrix Suite" \
      org.opencontainers.image.description="Synapse, Matrix Authentication Service, Element Web, Sable, Ketesa, Element Admin and PostgreSQL" \
      org.opencontainers.image.source="https://github.com/penalte/matrix-stack" \
      org.opencontainers.image.documentation="https://github.com/penalte/matrix-stack#readme" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.licenses="AGPL-3.0-only"
USER root
# Keep the numeric accounts that existing appdata volumes already use.
# Our entrypoint uses runuser. Drop the upstream entrypoint's unused Go helper.
RUN rm -f /usr/sbin/gosu \
    && apt-get update \
    && apt-get install -y --only-upgrade libzstd1 login.defs passwd \
    && apt-get install -y --no-install-recommends nginx openssl postgresql-17 supervisor \
    && rm -rf /var/lib/apt/lists/* \
    && test "$(id -u postgres):$(id -g postgres)" = "100:102" \
    && groupadd --system --gid 999 matrix-mas \
    && groupadd --system --gid 998 matrix-synapse \
    && useradd --system --no-create-home --uid 999 --gid matrix-mas matrix-mas \
    && useradd --system --no-create-home --uid 998 --gid matrix-synapse matrix-synapse

COPY --from=mas /usr/local/bin/mas-cli /usr/local/bin/mas-cli
COPY --from=mas /usr/local/share/mas-cli /usr/local/share/mas-cli
COPY --from=web /app /srv/element-web
COPY --from=sable /app /srv/sable
COPY --from=sable /sable-csp.conf /opt/matrix-suite/sable-csp.conf
COPY --from=ketesa /app/dist /srv/ketesa/admin
COPY --from=ketesa /app/LICENSE /usr/share/doc/ketesa/LICENSE
COPY --from=admin /app/dist /srv/element-admin
# Install the pinned provider and tested runtime updates without resolving unrelated packages.
COPY images/matrix-suite/build/*requirements.txt /tmp/
RUN python -m pip install --disable-pip-version-check --no-cache-dir --no-deps --only-binary=:all: --require-hashes -r /tmp/s3-requirements.txt -r /tmp/runtime-requirements.txt \
    && python -m pip check \
    && python -c "from s3_storage_provider import S3StorageProviderBackend"
COPY --from=restic/restic:0.20.0@sha256:93999df80d4ac6cb148e82d2ef1fe6a81996f17ff535e772723538211b31555a /usr/bin/restic /usr/local/bin/restic
COPY images/shared/ /opt/matrix-suite/
COPY images/matrix-suite/runtime/ /opt/matrix-suite/
COPY docs/examples/synapse.yaml docs/examples/mas.yaml docs/examples/postgresql.conf \
     docs/examples/rtc-registration.yaml docs/examples/element-web.yaml docs/examples/sable.yaml \
     docs/examples/support.yaml docs/examples/ketesa.yaml docs/examples/element-admin.yaml /opt/matrix-suite/examples/
RUN python -c "from pathlib import Path; assert all(not line.strip() or line.lstrip().startswith('#') for path in Path('/opt/matrix-suite/examples').iterdir() for line in path.read_text().splitlines()), 'Active setting in a configuration example'"
COPY LICENSE /usr/share/doc/matrix-suite/LICENSE
RUN ln -s /opt/matrix-suite/matrixctl /usr/local/bin/matrixctl \
    && echo "$VERSION" > /opt/matrix-suite/version \
    && chmod 0755 /opt/matrix-suite/matrixctl /opt/matrix-suite/entrypoint /opt/matrix-suite/healthcheck
VOLUME ["/data"]
EXPOSE 8080/tcp
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=10s --start-period=90s CMD ["/opt/matrix-suite/healthcheck"]
ENTRYPOINT ["/opt/matrix-suite/entrypoint"]
