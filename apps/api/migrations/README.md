Migraciones de la base de datos (Alembic).

- `0001_baseline.py` crea todo el esquema desde cero.
- El contenedor de la API corre `alembic upgrade head` al arrancar (ver `docker-entrypoint.sh`).
- Para un cambio de modelo: edita `app/models.py` y genera una migración nueva con
  `alembic revision --autogenerate -m "descripcion"` apuntando a una base Postgres.
