FROM python:3.12-slim AS runtime

COPY --from=ghcr.io/astral-sh/uv:0.12.7 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn \"$APP_MODULE\" --host 0.0.0.0 --port 8000"]

# До слияния PR № 9 берём сервер Access из зафиксированной ревизии.
FROM scratch AS access-source
ADD https://github.com/SergeyMotynga/olympiad-services.git#c83c7d2457d8fa4fb48b5f8942ec6fbeb15d76af /repo

FROM runtime AS access
COPY --from=access-source /repo/backend/ ./
COPY runtime/src/olympiad_runtime/api/ ./runtime/src/olympiad_runtime/api/
ARG SERVICE
ARG APP_MODULE
RUN uv sync --locked --no-dev --only-group codegen \
    && python generate_contracts.py \
    && uv sync --locked --no-dev --package olympiad-access

WORKDIR /app/services/${SERVICE}
ENV APP_MODULE=${APP_MODULE}

FROM runtime AS service
COPY pyproject.toml uv.lock .python-version ./
COPY runtime ./runtime
COPY contracts ./contracts
COPY generate_contracts.py .
COPY services ./services
COPY migrations ./migrations

ARG SERVICE
RUN if [ "$SERVICE" = "submissions" ]; then \
        uv sync --locked --no-dev --only-group codegen && python generate_contracts.py; \
    elif [ "$SERVICE" = "tasks-print" ]; then \
        uv sync --locked --no-dev --only-group codegen \
        && python generate_contracts.py \
        && apt-get update \
        && apt-get install -y --no-install-recommends fonts-dejavu-core \
        && rm -rf /var/lib/apt/lists/*; \
    fi
ARG APP_MODULE
RUN uv sync --locked --no-dev --package "olympiad-${SERVICE}"

WORKDIR /app/services/${SERVICE}
ENV APP_MODULE=${APP_MODULE}
