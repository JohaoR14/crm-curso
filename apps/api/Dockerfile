FROM python:3.12-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY migrations ./migrations
COPY scripts ./scripts
COPY alembic.ini docker-entrypoint.sh ./

RUN sed -i 's/\r$//' docker-entrypoint.sh \
    && chmod +x docker-entrypoint.sh \
    && mkdir -p /app/uploads \
    && useradd -r -s /usr/sbin/nologin app \
    && chown -R app:app /app

USER app

EXPOSE 8012

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -f http://localhost:8012/health || exit 1

# Aplica las migraciones (alembic upgrade head) y arranca la API.
# Con un comando (p. ej. el worker de Dramatiq) corre ese comando en su lugar.
ENTRYPOINT ["./docker-entrypoint.sh"]
