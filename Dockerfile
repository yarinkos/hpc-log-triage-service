# The base image and every dependency are pinned, so that builds are repeatable.
FROM python:3.12-alpine@sha256:f78d4aeebc7903c6a445e7480e2d765dc0f67e6d235564e66f1f556172e60612 AS base

# Install the dependencies in a separate stage, so that pip leaves nothing in the final image.
FROM base AS dependencies
COPY requirements.lock .
RUN python -m venv --without-pip /venv \
    && pip --python /venv/bin/python install --no-cache-dir --require-hashes \
        --only-binary :all: -r requirements.lock

FROM base
ENV PATH=/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LISTEN_HOST=0.0.0.0 \
    PORT=8080
WORKDIR /srv
COPY --from=dependencies /venv /venv
COPY runbooks/v2 runbooks/v2
COPY app app

# A number, not a name, so that Kubernetes can tell it is not root. The files belong to root,
# so the service cannot change its own code.
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s CMD ["python", "-c", \
    "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz', timeout=2)"]
CMD ["python", "-m", "app"]
