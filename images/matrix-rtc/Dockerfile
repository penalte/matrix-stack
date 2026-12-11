# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Matrix RTC: LiveKit and lk-jwt-service for Matrix Suite calls. Build from the
# repository root:
#   docker build -f images/matrix-rtc/Dockerfile -t matrix-rtc:local .

FROM livekit/livekit-server:v1.14.0@sha256:b0d5e14b41154c43a4b0128f58f82be2aa2ed1eaddbc4bb9aec2913b4fc23df2 AS livekit

FROM rust:1-alpine@sha256:18f976945a72e7862f00f6aa3b3c96e4abb0db4316dbb098498b0eb1b936c915 AS authorizer
WORKDIR /work
RUN apk add --no-cache musl-dev cmake make gcc g++ perl linux-headers python3
ADD --checksum=sha256:322525ef5804fb4f94672f122029ca000741e469dabc8385d21db3f4c37582f5 https://codeload.github.com/element-hq/lk-jwt-service/tar.gz/refs/tags/v0.11.0 /tmp/lk-jwt-service.tar.gz
COPY images/matrix-rtc/build/patch-lk-jwt-service.py /tmp/patch-lk-jwt-service.py
RUN tar -xzf /tmp/lk-jwt-service.tar.gz --strip-components=1 \
    && python3 /tmp/patch-lk-jwt-service.py \
    && cargo build --locked --release --jobs 4 -p lk-jwt-service --bin lk-jwt-service

FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
# CI passes the release version and commit. Local builds keep these defaults.
ARG VERSION=dev
ARG REVISION=unknown
LABEL org.opencontainers.image.title="PENALTE Matrix RTC" \
      org.opencontainers.image.description="LiveKit and lk-jwt-service for PENALTE Matrix Suite calls" \
      org.opencontainers.image.source="https://github.com/penalte/matrix-stack" \
      org.opencontainers.image.documentation="https://github.com/penalte/matrix-stack#readme" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.licenses="AGPL-3.0-only"
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl nginx python3 python3-yaml supervisor \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 997 matrix-rtc \
    && groupadd --system --gid 996 matrix-rtc-auth \
    && useradd --system --no-create-home --uid 997 --gid matrix-rtc matrix-rtc \
    && useradd --system --no-create-home --uid 996 --gid matrix-rtc-auth matrix-rtc-auth

COPY --from=livekit /livekit-server /usr/local/bin/livekit-server
COPY --from=authorizer /work/target/release/lk-jwt-service /usr/local/bin/lk-jwt-service
COPY images/shared/ /opt/matrix-rtc/
COPY images/matrix-rtc/runtime/ /opt/matrix-rtc/
COPY LICENSE /usr/share/doc/matrix-rtc/LICENSE
RUN chmod 0755 /opt/matrix-rtc/entrypoint /opt/matrix-rtc/healthcheck
VOLUME ["/data"]
EXPOSE 8080/tcp 30001/tcp 30002/udp
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD ["/opt/matrix-rtc/healthcheck"]
ENTRYPOINT ["/opt/matrix-rtc/entrypoint"]
