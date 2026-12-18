# Home Assistant's base image of the release the app is built for, pinned by
# tag AND digest, so a moved tag cannot change the image unnoticed; Dependabot
# proposes updates. Without a build.yaml the Supervisor passes no BUILD_FROM.
# Pick base-debian or base-python; look up the digest with
#   docker buildx imagetools inspect ghcr.io/home-assistant/base-debian:trixie-2026.11.0
FROM ghcr.io/home-assistant/base-debian:trixie-2026.11.0@sha256:d996c8f8ef0096a1ac3756766149b31b8171afc663068cc192f2bcab20f1b8c9

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

RUN \
    apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 \
    && rm -rf /var/lib/apt/lists/*

# Only when the app needs Python packages: requirements.txt pins every package
# with its hashes (uv pip compile --generate-hashes from requirements.in), so a
# build installs exactly the files reviewed
# COPY requirements.txt /tmp/
# RUN python3 -m venv /opt/venv \
#     && /opt/venv/bin/pip install --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/requirements.txt \
#     && rm /tmp/requirements.txt

COPY rootfs /
# The app's icon (the same as in the app store) for the header of the page,
# which serves it relative to its ingress path as icon.png
COPY icon.png /usr/local/share/ha-app/icon.png

ARG BUILD_ARCH BUILD_DATE BUILD_DESCRIPTION BUILD_NAME BUILD_REF BUILD_REPOSITORY BUILD_VERSION
# The version from config.yaml, which the Supervisor (and CI) pass at build
# time: shown at the bottom of the web page and as origin of the MQTT discovery
ENV APP_VERSION=${BUILD_VERSION}
# s6-overlay: warnings and errors only, no per-service start/stop info lines
ENV S6_VERBOSITY=1
LABEL \
    io.hass.name="${BUILD_NAME}" \
    io.hass.description="${BUILD_DESCRIPTION}" \
    io.hass.arch="${BUILD_ARCH}" \
    io.hass.type="addon" \
    io.hass.version=${BUILD_VERSION}
