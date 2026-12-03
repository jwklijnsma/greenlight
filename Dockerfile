# syntax=docker/dockerfile:1
#
# greenlight: turn red pull requests green with your own LLM.
#
#   docker run -d -p 127.0.0.1:8767:8767 \
#     --add-host=host.docker.internal:host-gateway \
#     -e GREENLIGHT_WEB_TOKEN="$(openssl rand -hex 24)" \
#     -e GITHUB_TOKEN=github_pat_... -e GREENLIGHT_GITHUB_REPOS=owner/name \
#     -v greenlight-data:/home/greenlight/.cache/greenlight ghcr.io/jwklijnsma/greenlight
#
# The LLM is not in this image; point OLLAMA_HOST at it (default: the Docker host).
# A full config file can be mounted at /etc/greenlight/config.yaml.

ARG PYTHON_VERSION=3.12

# ---------------------------------------------------------------- build
FROM python:${PYTHON_VERSION}-slim AS build

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
# hadolint ignore=DL3013
RUN pip install ".[lint]" \
 && greenlight --version \
 && ruff --version

# ---------------------------------------------------------------- runtime
FROM python:${PYTHON_VERSION}-slim

ARG VERSION=dev
ARG REVISION=unknown
LABEL org.opencontainers.image.title="greenlight" \
      org.opencontainers.image.description="Turn red pull requests green with your own LLM: fixes failing CI, review comments and lint on GitHub PRs and GitLab MRs" \
      org.opencontainers.image.source="https://github.com/jwklijnsma/greenlight" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}"

# git clones and pushes the PR branches. $HOME is writable for any UID (docker --user,
# OpenShift's random UIDs): runs and state live in ~/.cache/greenlight. Mount a volume there.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends git tini ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 1000 --gid 0 --home-dir /home/greenlight --create-home --shell /usr/sbin/nologin greenlight \
 && mkdir -p /home/greenlight/.cache/greenlight /etc/greenlight \
 && chmod 1777 /home/greenlight /home/greenlight/.cache /home/greenlight/.cache/greenlight

COPY --from=build /opt/venv /opt/venv

ENV PATH=/opt/venv/bin:$PATH \
    HOME=/home/greenlight \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RUFF_CACHE_DIR=/tmp/ruff \
    GIT_TERMINAL_PROMPT=0 \
    OLLAMA_HOST=http://host.docker.internal:11434

USER 1000:0
WORKDIR /home/greenlight
EXPOSE 8767

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8767/healthz', timeout=4); sys.exit(0)"]

STOPSIGNAL SIGINT
ENTRYPOINT ["tini", "--", "greenlight"]
CMD ["serve", "--bind", "0.0.0.0", "--port", "8767"]
