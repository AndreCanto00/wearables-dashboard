FROM --platform=linux/amd64 python:3.13.9-slim-bookworm@sha256:8cdd496996889eef0a8a7921c152c0a4a9f18a26c7a5e7257d3c90b431891894

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp

WORKDIR /app
COPY requirements-cloud.txt /tmp/requirements-cloud.txt
RUN python -m pip install --require-hashes -r /tmp/requirements-cloud.txt
COPY backend/ /app/backend/
COPY portfolio_demo/ /app/portfolio_demo/
COPY frontend/dist/ /app/frontend/dist/

# Compile once here: the base image has no compiled standard library, so each start would do it again.
RUN python -m compileall -q --invalidation-mode unchecked-hash /usr/local/lib/python3.13 /app

USER 65532:65532
CMD ["python", "-m", "uvicorn", "portfolio_demo.hosted_web:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
