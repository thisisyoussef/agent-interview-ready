FROM ghcr.io/astral-sh/uv:0.9.28 AS uv
FROM ollama/ollama:0.40.16

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON=3.12 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
ENV PATH="/app/.venv/bin:$PATH"
COPY briefing ./briefing
COPY scripts/serve-hosted-briefing.sh ./scripts/

ENTRYPOINT ["bash", "/app/scripts/serve-hosted-briefing.sh"]
