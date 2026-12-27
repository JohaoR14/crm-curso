"""Programador de tareas periódicas (corre dentro del worker de Dramatiq).

Un hilo por proceso revisa cada pocos segundos qué tareas de ``PERIODIC_TASKS``
ya toca ejecutar. Antes de correr una tarea toma un candado en Redis
(``SET key NX EX``), así que aunque Dramatiq levante varios procesos o haya
varias réplicas del worker, cada tarea corre **una sola vez** por intervalo.

Si Redis no está disponible (tests, desarrollo sin Redis), la tarea corre igual
en ese proceso: con un solo proceso no hay duplicados y nada se rompe.

Para agregar una tarea nueva, súmala a ``PERIODIC_TASKS`` (abajo) con un nombre
único, cada cuántos segundos corre y la función a llamar (sin argumentos).
"""
from __future__ import annotations

import importlib
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .config import get_settings

logger = logging.getLogger(__name__)

LOCK_PREFIX = "crm:periodic:"
TICK_SECONDS = 5


@dataclass
class PeriodicTask:
    name: str
    every_seconds: int
    target: str  # "modulo.importable:funcion" — se importa al ejecutar, sin ciclos de import
    last_run: float = field(default=0.0, repr=False)

    def resolve(self) -> Callable[[], object]:
        module_name, func_name = self.target.split(":", 1)
        return getattr(importlib.import_module(module_name), func_name)


# ─────────────────────────────────────────────────────────────────────────────
# LISTA DE TAREAS PERIÓDICAS
# Cada entrada corre una sola vez por intervalo aunque haya varios procesos.
# Para sumar una tarea: PeriodicTask("nombre_unico", segundos, "app.modulo:funcion").
# La función no recibe argumentos, abre y cierra su propia sesión de BD y no
# debe tardar más que su intervalo.
# ─────────────────────────────────────────────────────────────────────────────
PERIODIC_TASKS: list[PeriodicTask] = [
    # Avanza los nodos "Espera / Delay" y aplica los tiempos límite de las
    # automatizaciones (esperar respuesta, botones, lista, Flow).
    PeriodicTask("flow_timers", 30, "app.services.flow_engine.timers:run_flow_timers"),
    # Renueva los tokens de Instagram antes de que venzan (duran 60 días).
    PeriodicTask("instagram_token_refresh", 6 * 3600, "app.scheduler:run_instagram_token_refresh"),
    # Reintenta subir a Google Calendar las citas que no se pudieron subir al crearlas.
    PeriodicTask("google_calendar_sync", 600, "app.scheduler:run_google_calendar_sync"),
]


def run_instagram_token_refresh() -> None:
    from .db import SessionLocal
    from .services.instagram_token import refresh_expiring_tokens

    with SessionLocal() as db:
        renewed = refresh_expiring_tokens(db)
    if renewed:
        logger.info("Tokens de Instagram renovados: %s", renewed)


def run_google_calendar_sync() -> None:
    """Sube a Google Calendar las citas pendientes de sincronizar."""
    from .db import get_db
    from .services.google_calendar import sync_all_connections

    db = next(get_db())
    try:
        sync_all_connections(db)
    finally:
        db.close()


_redis_client = None
_redis_warned = False


def _get_redis():
    global _redis_client
    if _redis_client is None:
        import redis
        _redis_client = redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=2, socket_timeout=2)
    return _redis_client


def acquire_lock(name: str, ttl_seconds: int) -> bool:
    """True si este proceso ganó el turno de la tarea. Sin Redis devuelve True."""
    global _redis_warned
    try:
        client = _get_redis()
        return bool(client.set(f"{LOCK_PREFIX}{name}", "1", nx=True, ex=max(1, ttl_seconds)))
    except Exception:
        if not _redis_warned:
            logger.warning("Redis no disponible para el candado de tareas periódicas; se ejecutan sin candado")
            _redis_warned = True
        return True


def run_due_tasks(now: float | None = None, tasks: list[PeriodicTask] | None = None) -> list[str]:
    """Ejecuta las tareas a las que ya les toca. Devuelve los nombres ejecutados."""
    now = time.monotonic() if now is None else now
    ran: list[str] = []
    for task in PERIODIC_TASKS if tasks is None else tasks:
        if task.last_run and now - task.last_run < task.every_seconds:
            continue
        task.last_run = now
        # El candado dura un poco menos que el intervalo: si otro proceso ya la
        # corrió en esta ventana, este la salta.
        if not acquire_lock(task.name, task.every_seconds - 1):
            continue
        try:
            task.resolve()()
            ran.append(task.name)
        except Exception:
            logger.exception("Falló la tarea periódica %s", task.name)
    return ran


class Scheduler:
    def __init__(self, tick_seconds: int = TICK_SECONDS):
        self.tick_seconds = tick_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="crm-scheduler", daemon=True)
        self._thread.start()
        logger.info("Programador de tareas periódicas iniciado: %s", [t.name for t in PERIODIC_TASKS])

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                run_due_tasks()
            except Exception:
                logger.exception("Error en el programador de tareas periódicas")
            self._stop.wait(self.tick_seconds)


scheduler = Scheduler()
