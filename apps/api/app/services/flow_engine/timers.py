"""Avance de las automatizaciones por reloj.

Lo llama el programador periódico (app/scheduler.py) cada 30 s:

- Nodo "Espera / Delay": cuando vence su tiempo, la ejecución sigue por la
  salida normal.
- Nodos que esperan respuesta (esperar, botones, lista, Flow, esperar Flow):
  cuando vence el tiempo límite, si el nodo tiene conectada la salida
  "Sin respuesta" (handle ``timeout``) la ejecución sigue por ahí; si no, la
  ejecución queda como ``expired``.
- Ejecuciones colgadas en ``running`` más allá de su vencimiento: ``expired``.
"""
import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ...models import ConversationFlowEdge, ConversationFlowNode, FlowExecution, utcnow
from .engine import DEFAULT_EXPIRY_MINUTES, _execute_from, _find_next_node, _log

logger = logging.getLogger(__name__)

BATCH_SIZE = 200
TIMEOUT_HANDLE = "timeout"


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def process_due_executions(db: Session, now: datetime | None = None) -> int:
    """Procesa las ejecuciones vencidas. Devuelve cuántas tocó."""
    now = now or utcnow()
    due = db.execute(
        select(FlowExecution.id).where(
            FlowExecution.status.in_(["running", "waiting"]),
            FlowExecution.expires_at.is_not(None),
            FlowExecution.expires_at <= now,
        ).order_by(FlowExecution.expires_at).limit(BATCH_SIZE)
    ).scalars().all()

    handled = 0
    for execution_id in due:
        try:
            if _process_one(db, execution_id, now):
                handled += 1
        except Exception:
            db.rollback()
            logger.exception("Falló el avance por tiempo de la ejecución %s", execution_id)
    return handled


def _claim(db: Session, execution: FlowExecution, now: datetime) -> bool:
    """Toma la ejecución de forma atómica: si un mensaje entrante (u otro
    proceso) ya la movió, el UPDATE no afecta filas y se salta."""
    result = db.execute(
        update(FlowExecution)
        .where(
            FlowExecution.id == execution.id,
            FlowExecution.status == execution.status,
            FlowExecution.current_node_id == execution.current_node_id,
            FlowExecution.expires_at <= now,
        )
        .values(status="running", expires_at=now + timedelta(minutes=DEFAULT_EXPIRY_MINUTES))
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if result.rowcount != 1:
        return False
    db.refresh(execution)
    return True


def _process_one(db: Session, execution_id: str, now: datetime) -> bool:
    execution = db.get(FlowExecution, execution_id)
    if not execution or execution.status not in ("running", "waiting"):
        return False
    expires_at = _aware(execution.expires_at)
    if expires_at is None or expires_at > now:
        return False

    previous_status = execution.status
    node = db.get(ConversationFlowNode, execution.current_node_id) if execution.current_node_id else None

    if previous_status == "running" or node is None:
        execution.status = "expired"
        _log(db, execution.id, execution.current_node_id, "expired", "Venció sin avanzar")
        db.commit()
        return True

    if node.type == "delay":
        next_handle = "default"
        next_node = _find_next_node(db, execution.flow_id, node.id, next_handle)
    else:
        edge = db.scalar(select(ConversationFlowEdge).where(
            ConversationFlowEdge.flow_id == execution.flow_id,
            ConversationFlowEdge.source_node_id == node.id,
            ConversationFlowEdge.source_handle == TIMEOUT_HANDLE,
        ))
        next_node = db.get(ConversationFlowNode, edge.target_node_id) if edge else None
        if next_node is None:
            execution.status = "expired"
            _log(db, execution.id, node.id, "expired", "Tiempo límite sin respuesta")
            db.commit()
            return True

    if not _claim(db, execution, now):
        return False

    if node.type != "delay":
        state = json.loads(execution.state_json or "{}")
        state["timed_out"] = True
        execution.state_json = json.dumps(state)

    _log(db, execution.id, node.id, "timer", json.dumps({"node_type": node.type}))
    if next_node is None:
        execution.status = "completed"
        _log(db, execution.id, node.id, "completed", "No next node")
        db.commit()
        return True

    execution.current_node_id = next_node.id
    _execute_from(db, execution, next_node)
    return True


def run_flow_timers() -> None:
    """Punto de entrada del programador periódico (abre su propia sesión)."""
    from ...db import get_db

    db = next(get_db())
    try:
        count = process_due_executions(db)
        if count:
            logger.info("Automatizaciones avanzadas por tiempo: %d", count)
    finally:
        db.close()
