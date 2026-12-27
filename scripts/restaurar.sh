#!/usr/bin/env bash
# Restaura un respaldo hecho con respaldo.sh. REEMPLAZA los datos actuales.
#
# Uso, desde la carpeta del CRM:   ./scripts/restaurar.sh respaldos/respaldo-AAAAMMDD-HHMM.tar.gz
set -euo pipefail

cd "$(dirname "$0")/.."
ARCHIVO=${1:-}
if [ -z "$ARCHIVO" ] || [ ! -f "$ARCHIVO" ]; then
  echo "Indica el respaldo. Los que tienes:"
  ls -1 respaldos/respaldo-*.tar.gz 2>/dev/null || echo "  (no hay respaldos en respaldos/)"
  exit 1
fi

echo "Esto reemplaza TODOS los datos actuales del CRM por los de $ARCHIVO."
read -r -p "Escribe SI para continuar: " OK
[ "$OK" = "SI" ] || { echo "Cancelado."; exit 1; }

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
tar xzf "$ARCHIVO" -C "$TMP"

if [ -f .env ] && ! cmp -s .env "$TMP/env"; then
  cp .env ".env.antes-de-restaurar"
  echo "Tu .env actual quedó guardado como .env.antes-de-restaurar"
fi
cp "$TMP/env" .env

echo "1/4 Deteniendo el CRM..."
docker compose stop api worker web

echo "2/4 Restaurando la base de datos..."
docker compose up -d postgres
until docker compose exec -T postgres pg_isready -U crm -d crm >/dev/null 2>&1; do sleep 1; done
docker compose exec -T postgres pg_restore -U crm -d crm --clean --if-exists --no-owner < "$TMP/base-de-datos.dump"

echo "3/4 Restaurando los archivos subidos..."
docker compose run --rm --no-deps -T --entrypoint sh api -c 'rm -rf /app/uploads/* && tar xzf - -C /app' < "$TMP/archivos.tar.gz"

echo "4/4 Encendiendo el CRM..."
docker compose up -d

echo "Listo: el CRM quedó como en $ARCHIVO"
