# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Matrix RTC: LiveKit and lk-jwt-service for Matrix Suite calls. Build from the
# repository root:
#   docker build -f images/matrix-rtc/Dockerfile -t matrix-rtc:local .

FROM livekit/livekit-server:v1.14.1@sha256:d5156d09b1053fd51a11d4cb568031185813044ea6a93a19363705fa270b1b3c AS livekit

FROM rust:1-alpine@sha256:8d4d01b8a90fa378730b35ca7a07c6dae02c95a3b4ca5e4905807206f26ae997 AS authorizer
WORKDIR /work
RUN apk add --no-cache musl-dev cmake make gcc g++ perl linux-headers python3
ADD --checksum=sha256:322525ef5804fb4f94672f122029ca000741e469dabc8385d21db3f4c37582f5 https://codeload.github.com/element-hq/lk-jwt-service/tar.gz/refs/tags/v0.11.0 /tmp/lk-jwt-service.tar.gz
COPY images/matrix-rtc/build/patch-lk-jwt-service.py /tmp/patch-lk-jwt-service.py
RUN tar -xzf /tmp/lk-jwt-service.tar.gz --strip-components=1 \
    && python3 /tmp/patch-lk-jwt-service.py \
    && cargo build --locked --release --jobs 4 -p lk-jwt-service --bin lk-jwt-service

FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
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
COPY --from=restic/restic:0.20.0@sha256:93999df80d4ac6cb148e82d2ef1fe6a81996f17ff535e772723538211b31555a /usr/bin/restic /usr/local/bin/restic
COPY images/shared/ /opt/matrix-rtc/
COPY images/matrix-rtc/runtime/ /opt/matrix-rtc/
COPY LICENSE /usr/share/doc/matrix-rtc/LICENSE
RUN ln -s /opt/matrix-rtc/matrixctl /usr/local/bin/matrixctl \
    && echo "$VERSION" > /opt/matrix-rtc/version \
    && chmod 0755 /opt/matrix-rtc/matrixctl /opt/matrix-rtc/entrypoint /opt/matrix-rtc/healthcheck
VOLUME ["/data"]
EXPOSE 8080/tcp 30001/tcp 30002/udp
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD ["/opt/matrix-rtc/healthcheck"]
ENTRYPOINT ["/opt/matrix-rtc/entrypoint"]
