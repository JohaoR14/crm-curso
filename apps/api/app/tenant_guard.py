"""Guarda automática del ORM: filtra todas las consultas por tenant_id de la sesión.

Se activa cuando `db.info["tenant_id"]` está fijado (lo hace `get_current_user`).
Los webhooks, workers y servicios de fondo no lo fijan y siguen filtrando explícitamente.

Limitación conocida: no cubre un FK que apunte a una fila ajena sin cargarla.
"""
import logging
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session, ORMExecuteState

logger = logging.getLogger(__name__)


def _has_tenant_id(mapper) -> bool:
    return "tenant_id" in {c.key for c in mapper.columns}


def install_tenant_guard(session_factory):
    """Registra los eventos en la session factory (o la clase Session)."""

    @event.listens_for(session_factory, "do_orm_execute")
    def _filter_by_tenant(execute_state: ORMExecuteState):
        tid = execute_state.session.info.get("tenant_id")
        if not tid:
            return
        if not execute_state.is_select:
            return
        # Add tenant filter to every mapped entity in the statement
        for mapper_entity in (execute_state.all_mappers or []):
            mapper = mapper_entity
            if _has_tenant_id(mapper):
                execute_state.statement = execute_state.statement.filter(
                    mapper.columns["tenant_id"] == tid
                )

    @event.listens_for(session_factory, "before_flush")
    def _check_inserts(session: Session, flush_context, instances):
        tid = session.info.get("tenant_id")
        if not tid:
            return
        for obj in session.new:
            mapper = inspect(type(obj), raiseerr=False)
            if mapper is None:
                continue
            if _has_tenant_id(mapper):
                obj_tid = getattr(obj, "tenant_id", None)
                if obj_tid and obj_tid != tid:
                    raise ValueError(
                        f"Intento de insertar {type(obj).__name__} con tenant_id={obj_tid} "
                        f"en sesión de tenant_id={tid}"
                    )
