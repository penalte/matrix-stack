# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
FROM oci.element.io/matrix-authentication-service:1.31.0@sha256:6010a05083a0a05458acbd534a55d040e73a3ea181a2c2f0b1c1abc7a2c37469 AS mas
FROM livekit/livekit-server:v1.14.0@sha256:b0d5e14b41154c43a4b0128f58f82be2aa2ed1eaddbc4bb9aec2913b4fc23df2 AS livekit
FROM oci.element.io/element-web:v1.12.36@sha256:8812792403c7b9f94c0cd433bd2eb8dd9f1eb8a7908261aece71c1d5e2540561 AS web

FROM rust:1-alpine@sha256:18f976945a72e7862f00f6aa3b3c96e4abb0db4316dbb098498b0eb1b936c915 AS rtc_auth
WORKDIR /work
RUN apk add --no-cache musl-dev cmake make gcc g++ perl linux-headers python3
ADD --checksum=sha256:322525ef5804fb4f94672f122029ca000741e469dabc8385d21db3f4c37582f5 https://codeload.github.com/element-hq/lk-jwt-service/tar.gz/refs/tags/v0.11.0 /tmp/rtc.tar.gz
COPY image/patch-rtc.py /tmp/patch-rtc.py
RUN tar -xzf /tmp/rtc.tar.gz --strip-components=1 \
    && python3 /tmp/patch-rtc.py \
    && cargo build --locked --release --jobs 4 -p lk-jwt-service --bin lk-jwt-service

FROM ghcr.io/pnpm/pnpm:12@sha256:c1e1c5314d3d41c540c138073b33094f482ebbff3e8b6f80e3ad62157664377c AS pnpm
FROM node:26-bullseye@sha256:784b1bb050f6bf8ccfdc28d9d07ad07d15ab9d72eee5867f875ba219abec2611 AS admin
COPY --from=pnpm /opt/pnpm /opt/pnpm
ENV PATH="/opt/pnpm:${PATH}"
WORKDIR /app
ADD --checksum=sha256:7e28f7c3b0b808d01cafab4729aaa4d54fee0c9440b3abff79105a306da8f29f https://codeload.github.com/element-hq/element-admin/tar.gz/refs/tags/v0.1.21 /tmp/element-admin.tar.gz
COPY image/prepare-admin.mjs /tmp/prepare-admin.mjs
RUN tar -xzf /tmp/element-admin.tar.gz --strip-components=1 \
    && node /tmp/prepare-admin.mjs \
    && pnpm install --frozen-lockfile \
    && pnpm run build

FROM oci.element.io/synapse:v1.167.0@sha256:f71842bcef5d2b5e233944500f60ac1e11220425dccb125f8e1212ec25e3138a
LABEL org.opencontainers.image.title="PENALTE Matrix Suite" \
      org.opencontainers.image.source="https://github.com/penalte/matrix-suite" \
      org.opencontainers.image.licenses="AGPL-3.0-only"
USER root
# Preserve the numeric accounts used by existing appdata volumes.
RUN apt-get update \
    && apt-get install -y --no-install-recommends nginx openssl postgresql-17 supervisor \
    && rm -rf /var/lib/apt/lists/* \
    && test "$(id -u postgres):$(id -g postgres)" = "100:102" \
    && groupadd --system --gid 999 matrix-mas \
    && groupadd --system --gid 998 matrix-synapse \
    && groupadd --system --gid 997 matrix-rtc \
    && groupadd --system --gid 996 matrix-rtc-auth \
    && useradd --system --no-create-home --uid 999 --gid matrix-mas matrix-mas \
    && useradd --system --no-create-home --uid 998 --gid matrix-synapse matrix-synapse \
    && useradd --system --no-create-home --uid 997 --gid matrix-rtc matrix-rtc \
    && useradd --system --no-create-home --uid 996 --gid matrix-rtc-auth matrix-rtc-auth

COPY --from=mas /usr/local/bin/mas-cli /usr/local/bin/mas-cli
COPY --from=mas /usr/local/share/mas-cli /usr/local/share/mas-cli
COPY --from=rtc_auth /work/target/release/lk-jwt-service /usr/local/bin/lk-jwt-service
COPY --from=livekit /livekit-server /usr/local/bin/livekit-server
COPY --from=web /app /srv/element-web
COPY --from=admin /app/dist /srv/element-admin
COPY image/ /opt/matrix-suite/
COPY LICENSE /usr/share/doc/matrix-suite/LICENSE
RUN chmod 0755 /opt/matrix-suite/entrypoint /opt/matrix-suite/healthcheck
VOLUME ["/data"]
EXPOSE 8080/tcp 30001/tcp 30002/udp
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=10s --start-period=90s CMD ["/opt/matrix-suite/healthcheck"]
ENTRYPOINT ["/opt/matrix-suite/entrypoint"]
