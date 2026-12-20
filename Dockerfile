FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
# The tools for the build (Babel) come from the dev group. The final image does not get them.
RUN uv sync --locked --no-install-project
COPY src src
COPY schema schema
COPY babel.cfg ./
# The compiled catalogs are not in git. Build them here, then install the package with them.
RUN uv run --no-sync pybabel compile -d src/bodyhook_coach/locale \
 && uv sync --locked --no-dev --no-editable

FROM python:3.13-slim
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin bodyhook \
 && mkdir /data && chown bodyhook /data
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    BODYHOOK_DB=/data/bodyhook.sqlite3
USER bodyhook
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
# Plain HTTP. Put a reverse proxy with TLS in front.
CMD ["uvicorn", "--factory", "bodyhook_coach.app:create_app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
