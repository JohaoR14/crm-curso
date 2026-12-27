import json
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from ..auth import get_current_user
from ..db import get_db
from ..models import (
    ConversationFlow, ConversationFlowEdge, ConversationFlowNode,
    FlowExecution, User,
)
from ..permissions import require_permission
from ..schemas import (
    ConversationFlowCreateRequest, ConversationFlowDetailOut, ConversationFlowOut,
    ConversationFlowUpdateRequest, FlowEdgeOut, FlowExecutionOut, FlowNodeOut,
    SaveFlowCanvasRequest,
)

router = APIRouter(prefix="/api/automations", tags=["automations"])


def _enrich(flow: ConversationFlow, db: Session) -> dict:
    node_count = db.scalar(
        select(func.count()).where(ConversationFlowNode.flow_id == flow.id)
    ) or 0
    exec_count = db.scalar(
        select(func.count()).where(FlowExecution.flow_id == flow.id)
    ) or 0
    d = {c.name: getattr(flow, c.name) for c in flow.__table__.columns}
    d["node_count"] = node_count
    d["execution_count"] = exec_count
    return d


@router.get("", response_model=list[ConversationFlowOut])
def list_flows(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "conversations", "view")
    flows = db.execute(
        select(ConversationFlow).where(ConversationFlow.tenant_id == user.tenant_id)
        .order_by(ConversationFlow.updated_at.desc())
    ).scalars().all()
    return [_enrich(f, db) for f in flows]


@router.post("", response_model=ConversationFlowDetailOut, status_code=201)
def create_flow(
    body: ConversationFlowCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "create")
    flow = ConversationFlow(
        tenant_id=user.tenant_id,
        name=body.name,
        trigger_type=body.trigger_type,
        trigger_config_json=body.trigger_config_json,
    )
    db.add(flow)
    db.flush()

    start_node = ConversationFlowNode(
        id=str(uuid.uuid4()),
        flow_id=flow.id,
        type="start",
        config_json="{}",
        position_x=250,
        position_y=50,
    )
    db.add(start_node)
    db.commit()
    db.refresh(flow)

    d = _enrich(flow, db)
    d["nodes"] = [start_node]
    d["edges"] = []
    return d


@router.get("/{flow_id}", response_model=ConversationFlowDetailOut)
def get_flow(flow_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "conversations", "view")
    flow = db.get(ConversationFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404)
    nodes = db.execute(
        select(ConversationFlowNode).where(ConversationFlowNode.flow_id == flow_id)
    ).scalars().all()
    edges = db.execute(
        select(ConversationFlowEdge).where(ConversationFlowEdge.flow_id == flow_id)
    ).scalars().all()
    d = _enrich(flow, db)
    d["nodes"] = nodes
    d["edges"] = edges
    return d


@router.put("/{flow_id}", response_model=ConversationFlowOut)
def update_flow(
    flow_id: str,
    body: ConversationFlowUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "edit")
    flow = db.get(ConversationFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404)
    if body.name is not None:
        flow.name = body.name
    if body.trigger_type is not None:
        flow.trigger_type = body.trigger_type
    if body.trigger_config_json is not None:
        flow.trigger_config_json = body.trigger_config_json
    db.commit()
    db.refresh(flow)
    return _enrich(flow, db)


@router.delete("/{flow_id}", status_code=204)
def delete_flow(flow_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "conversations", "delete")
    flow = db.get(ConversationFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404)
    db.execute(
        ConversationFlowEdge.__table__.delete().where(ConversationFlowEdge.flow_id == flow_id)
    )
    db.execute(
        ConversationFlowNode.__table__.delete().where(ConversationFlowNode.flow_id == flow_id)
    )
    db.delete(flow)
    db.commit()


@router.post("/{flow_id}/activate", response_model=ConversationFlowOut)
def activate_flow(flow_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "conversations", "edit")
    flow = db.get(ConversationFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404)
    nodes = db.execute(
        select(ConversationFlowNode).where(ConversationFlowNode.flow_id == flow_id)
    ).scalars().all()
    if len(nodes) < 2:
        raise HTTPException(400, "El flujo necesita al menos 2 nodos")
    flow.status = "active"
    db.commit()
    db.refresh(flow)
    return _enrich(flow, db)


@router.post("/{flow_id}/deactivate", response_model=ConversationFlowOut)
def deactivate_flow(flow_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_permission(user, "conversations", "edit")
    flow = db.get(ConversationFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404)
    flow.status = "paused"
    db.commit()
    db.refresh(flow)
    return _enrich(flow, db)


@router.put("/{flow_id}/canvas", response_model=ConversationFlowDetailOut)
def save_canvas(
    flow_id: str,
    body: SaveFlowCanvasRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "edit")
    flow = db.get(ConversationFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404)

    # Validar nodos: tipo conocido y wa_flow_id pertenece al tenant
    from ..services.flow_engine.node_handlers import HANDLERS
    for n in body.nodes:
        if n.type not in HANDLERS:
            raise HTTPException(422, f"Tipo de nodo desconocido: '{n.type}'")
        if n.type == "send_flow" and n.config_json:
            import json as _json
            try:
                cfg = _json.loads(n.config_json) if isinstance(n.config_json, str) else n.config_json
            except Exception:
                cfg = {}
            wfid = cfg.get("wa_flow_id")
            if wfid:
                from ..models import WhatsAppFlow
                wf = db.scalar(select(WhatsAppFlow).where(WhatsAppFlow.id == wfid, WhatsAppFlow.tenant_id == user.tenant_id))
                if not wf:
                    raise HTTPException(404, "WhatsApp Flow no encontrado")

    db.execute(
        ConversationFlowEdge.__table__.delete().where(ConversationFlowEdge.flow_id == flow_id)
    )
    db.execute(
        ConversationFlowNode.__table__.delete().where(ConversationFlowNode.flow_id == flow_id)
    )

    node_id_map: dict[str, str] = {}
    new_nodes = []
    for i, n in enumerate(body.nodes):
        old_id = n.id or f"node-{i}"
        new_id = str(uuid.uuid4())
        node_id_map[old_id] = new_id
        node = ConversationFlowNode(
            id=new_id,
            flow_id=flow_id,
            type=n.type,
            config_json=n.config_json,
            position_x=n.position_x,
            position_y=n.position_y,
        )
        db.add(node)
        new_nodes.append(node)

    new_edges = []
    for e in body.edges:
        src = node_id_map.get(e.source_node_id, e.source_node_id)
        tgt = node_id_map.get(e.target_node_id, e.target_node_id)
        edge = ConversationFlowEdge(
            flow_id=flow_id,
            source_node_id=src,
            source_handle=e.source_handle,
            target_node_id=tgt,
        )
        db.add(edge)
        new_edges.append(edge)

    db.commit()
    db.refresh(flow)
    d = _enrich(flow, db)
    d["nodes"] = new_nodes
    d["edges"] = new_edges
    return d


@router.get("/{flow_id}/executions", response_model=list[FlowExecutionOut])
def list_executions(
    flow_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "view")
    flow = db.get(ConversationFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404)
    execs = db.execute(
        select(FlowExecution).where(FlowExecution.flow_id == flow_id)
        .order_by(FlowExecution.created_at.desc()).limit(100)
    ).scalars().all()
    results = []
    for ex in execs:
        results.append({
            "id": ex.id,
            "flow_id": ex.flow_id,
            "flow_name": flow.name,
            "conversation_id": ex.conversation_id,
            "contact_name": "",
            "current_node_id": ex.current_node_id,
            "status": ex.status,
            "created_at": ex.created_at,
            "updated_at": ex.updated_at,
        })
    return results
