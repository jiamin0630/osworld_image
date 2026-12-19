# L0 read-only base image for Playwright-backed sites and offline browser probes.
# Pre-bakes Playwright 1.55.0 + Chromium/Firefox/WebKit + aiohttp 3.12.15 + uv
# so sites like yottaminx_web build with <1 MiB delta.
FROM mcr.microsoft.com/playwright/python:v1.55.0-noble@sha256:640d578aae63cfb632461d1b0aecb01414e4e020864ac3dd45a868dc0eff3078
RUN echo "uv==0.12.1 --hash=sha256:27211df9b277f440dea438a4e525ba40250fb721ad39b8927eefc2d91f9aea15" > /tmp/uv.txt && python3 -m pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes -r /tmp/uv.txt && rm /tmp/uv.txt

ENV PYTHONUNBUFFERED=1 \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never

COPY requirements.lock /tmp/requirements.lock
RUN uv pip install --system --no-cache -r /tmp/requirements.lock \
    && rm -f /tmp/requirements.lock
