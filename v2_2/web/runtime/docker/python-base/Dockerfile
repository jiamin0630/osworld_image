FROM docker.io/library/python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN echo "uv==0.12.1 --hash=sha256:27211df9b277f440dea438a4e525ba40250fb721ad39b8927eefc2d91f9aea15" > /tmp/uv.txt && python -m pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes -r /tmp/uv.txt && rm /tmp/uv.txt
ENV PYTHONUNBUFFERED=1 \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never
