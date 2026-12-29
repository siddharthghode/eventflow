# Stage 1: build the Python virtual environment with pinned dependencies.
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r /tmp/requirements.txt \
    && pip uninstall -y pip

# Stage 2: minimal non-root runtime image shared by API, migrations, relay, and workers.
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=config.settings.development \
    PROMETHEUS_MULTIPROC_DIR=/tmp/prometheus_multiproc

RUN groupadd --system --gid 1000 eventflow \
    && useradd --system --uid 1000 --gid 1000 --create-home --home-dir /home/eventflow eventflow

COPY --from=builder /opt/venv /opt/venv

# Remove unused system pip/ensurepip from the runtime image to reduce attack surface
# and avoid phantom vendor SBOM metadata (e.g., setuptools==70.3.0 in pip's bom.cdx.json).
RUN rm -rf /usr/local/lib/python3.12/site-packages/pip* \
           /usr/local/lib/python3.12/ensurepip \
           /usr/local/bin/pip*

WORKDIR /app
COPY --chown=eventflow:eventflow . /app
RUN mkdir -p /app/staticfiles /tmp/prometheus_multiproc \
    && chown eventflow:eventflow /app/staticfiles /tmp/prometheus_multiproc

USER eventflow

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; r=urllib.request.Request('http://127.0.0.1:8000/api/health/', headers={'Host':'localhost'}); urllib.request.urlopen(r, timeout=3)"]

CMD ["gunicorn", "config.wsgi:application", "--config", "config/gunicorn.conf.py", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "60", "--access-logfile", "-", "--error-logfile", "-"]
