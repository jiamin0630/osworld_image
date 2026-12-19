# L0 read-only base image for workplace suite.
# Built directly FROM locked osworld-web/python-base so Python layers are shared.
FROM osworld-web/python-base:v1

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --uid 1000 --create-home --shell /bin/bash app \
    && install -d -o app -g app /app

COPY requirements.lock /tmp/requirements.lock
RUN uv pip install --system --no-cache -r /tmp/requirements.lock \
    && rm -f /tmp/requirements.lock

WORKDIR /app
USER app
