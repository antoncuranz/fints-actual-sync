FROM python:3.15-slim AS build
# renovate: datasource=pypi depName=uv
ARG UV_VERSION=0.13.13
RUN python -m pip install --no-cache-dir "uv==$UV_VERSION"
# lxml is built from source: the fints pin requires lxml <6.1, which has no
# wheels for Python 3.15
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc git libc6-dev libxml2-dev libxslt1-dev zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --python 3.15

FROM python:3.15-slim
RUN apt-get update && apt-get install -y --no-install-recommends libxml2 libxslt1.1 \
    && rm -rf /var/lib/apt/lists/*
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --from=build /app/.venv .venv
RUN python -c "import lxml.etree, fints"
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
