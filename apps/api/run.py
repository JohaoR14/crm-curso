"""Crea las tablas en una base SQLite local de desarrollo (sin Alembic).

En Docker / Postgres el esquema lo crean las migraciones: `alembic upgrade head`.
"""
from app.db import Base, engine
from app.seed import seed_profiles

Base.metadata.create_all(bind=engine)
seed_profiles()
print("Tablas creadas.")
