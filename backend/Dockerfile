# FINORA API — multi-arch (amd64 / arm64 e.g. Raspberry Pi 5)
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

FROM base AS deps
COPY requirements.txt .
RUN pip install --prefix=/install -r requirements.txt

FROM base AS runtime
RUN groupadd --system finora && useradd --system --gid finora --home /app finora
COPY --from=deps /install /usr/local
COPY --chown=finora:finora . .
USER finora
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health').status==200 else 1)"
# The API applies pending MongoDB index migrations at start-up (or run: python -m app.cli migrate).
# Two workers suits a Pi 5; scale with FINORA_WORKERS.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${FINORA_WORKERS:-2} --proxy-headers --forwarded-allow-ips='*'"]
