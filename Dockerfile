FROM node:22.23.3-bookworm-slim AS dependencies
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv git curl ca-certificates ripgrep procps tini ffmpeg jq \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund \
    && node node_modules/@anthropic-ai/claude-code/install.cjs \
    && npm cache clean --force
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir pip==25.3 yt-dlp==2025.10.14
ENV PATH="/opt/venv/bin:/app/node_modules/.bin:${PATH}" \
    PYTHONUNBUFFERED=1 PI_OS_ADMIN_HOME=/data AGENT_REPOSITORY=/app \
    HOME=/data/home AGENT_WORKSPACE=/workspace DISABLE_TELEMETRY=1 \
    GRAPHITI_TELEMETRY_ENABLED=false HF_HOME=/data/huggingface
FROM dependencies AS graph-dependencies
COPY requirements-graph.lock /app/requirements-graph.lock
RUN pip install --no-cache-dir -r /app/requirements-graph.lock --extra-index-url https://download.pytorch.org/whl/cpu

FROM golang:1.23-bookworm AS plugin-build
WORKDIR /plugin
COPY plugin/go.mod ./
COPY plugin/ .
RUN CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o /out/holyarr-agent-plugin-amd64 .
RUN CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags="-s -w" -o /out/holyarr-agent-plugin-arm64 .
RUN CGO_ENABLED=0 GOOS=linux GOARCH=arm GOARM=7 go build -trimpath -ldflags="-s -w" -o /out/holyarr-agent-plugin-armv7 .

FROM dependencies AS base
COPY pyproject.toml ./
COPY src ./src
COPY scripts ./scripts
COPY pi ./pi
RUN chmod -R a+rX src scripts pi && chmod a+r package.json package-lock.json pyproject.toml \
    && pip install --no-cache-dir . && mkdir -p /data/home /workspace && chown -R node:node /data /workspace
USER node
WORKDIR /workspace
ENTRYPOINT ["/usr/bin/tini", "--", "agent-runtime"]
CMD ["api"]

FROM base AS memory
USER root
COPY --from=graph-dependencies /opt/venv /opt/venv
USER node
CMD ["memory"]
