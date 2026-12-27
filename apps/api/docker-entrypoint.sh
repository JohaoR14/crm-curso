#!/bin/sh
# Arranque del contenedor de la API:
#   1) crea o actualiza las tablas de la base de datos (alembic upgrade head)
#   2) arranca la API en el puerto 8012
# Si se le pasa un comando (por ejemplo el worker de Dramatiq), corre ese comando en su lugar.
set -e

if [ "$#" -gt 0 ]; then
  exec "$@"
fi

echo "Aplicando migraciones de la base de datos..."
alembic upgrade head

echo "Arrancando la API en el puerto 8012..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8012 --proxy-headers --forwarded-allow-ips='*'
