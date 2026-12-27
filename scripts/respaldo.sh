#!/usr/bin/env bash
# Respaldo completo del CRM: base de datos, archivos subidos (fotos, audios,
# documentos) y el archivo .env (sin él no se pueden leer las claves guardadas).
#
# Uso, desde la carpeta del CRM:   ./scripts/respaldo.sh
# Deja un archivo en respaldos/ y borra los de más de 14 días.
set -euo pipefail

cd "$(dirname "$0")/.."
DIAS_A_GUARDAR=${DIAS_A_GUARDAR:-14}
FECHA=$(date +%Y%m%d-%H%M)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

mkdir -p respaldos
chmod 700 respaldos

echo "1/3 Copiando la base de datos..."
docker compose exec -T postgres pg_dump -U crm -d crm -Fc > "$TMP/base-de-datos.dump"

echo "2/3 Copiando los archivos subidos..."
docker compose exec -T api tar czf - -C /app uploads > "$TMP/archivos.tar.gz"

echo "3/3 Copiando la configuración (.env)..."
cp .env "$TMP/env"

ARCHIVO="respaldos/respaldo-$FECHA.tar.gz"
tar czf "$ARCHIVO" -C "$TMP" base-de-datos.dump archivos.tar.gz env
chmod 600 "$ARCHIVO"

find respaldos -name 'respaldo-*.tar.gz' -mtime +"$DIAS_A_GUARDAR" -delete

echo "Listo: $ARCHIVO ($(du -h "$ARCHIVO" | cut -f1))"
echo "Guárdalo también fuera del servidor: tiene tus datos y tus claves."
