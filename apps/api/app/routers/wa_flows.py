import json
import logging
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..auth import get_current_user
from ..db import get_db
from ..models import Channel, User, WhatsAppFlow
from ..permissions import require_permission
from ..schemas import (
    FlowValidationResult,
    WhatsAppFlowCreateRequest,
    WhatsAppFlowDetailOut,
    WhatsAppFlowOut,
    WhatsAppFlowUpdateRequest,
)
from ..services.wa_flows import compile_flow, validate_flow
from ..services.wa_flows.components import COMPONENT_REGISTRY
from ..services.wa_flows.meta_client import generate_rsa_keypair, get_flows_client
from ..secrets import encrypt_credentials, decrypt_credentials

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/wa-flows", tags=["wa-flows"])


@router.get("", response_model=list[WhatsAppFlowOut])
def list_flows(
    channel_id: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "view")
    from sqlalchemy import select
    q = select(WhatsAppFlow).where(WhatsAppFlow.tenant_id == user.tenant_id)
    if channel_id:
        q = q.where(WhatsAppFlow.channel_id == channel_id)
    flows = db.execute(q.order_by(WhatsAppFlow.updated_at.desc())).scalars().all()
    return [WhatsAppFlowOut.model_validate(f) for f in flows]


@router.get("/components")
def get_components(user: User = Depends(get_current_user)):
    require_permission(user, "conversations", "view")
    return {k: v.to_dict() for k, v in COMPONENT_REGISTRY.items()}


@router.get("/{flow_id}", response_model=WhatsAppFlowDetailOut)
def get_flow(
    flow_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "view")
    flow = db.get(WhatsAppFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404, "Flow no encontrado")
    return WhatsAppFlowDetailOut.model_validate(flow)


@router.post("", response_model=WhatsAppFlowDetailOut, status_code=201)
def create_flow(
    req: WhatsAppFlowCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "create")
    channel = db.get(Channel, req.channel_id)
    if not channel or channel.tenant_id != user.tenant_id:
        raise HTTPException(404, "Canal no encontrado")
    if channel.type != "whatsapp":
        raise HTTPException(400, "Solo WhatsApp soporta Flows")

    flow = WhatsAppFlow(
        tenant_id=user.tenant_id,
        channel_id=channel.id,
        name=req.name,
    )
    db.add(flow)
    db.commit()
    db.refresh(flow)
    return WhatsAppFlowDetailOut.model_validate(flow)


@router.put("/{flow_id}", response_model=WhatsAppFlowDetailOut)
def update_flow(
    flow_id: str,
    req: WhatsAppFlowUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "edit")
    flow = db.get(WhatsAppFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404, "Flow no encontrado")
    if flow.status == "published":
        raise HTTPException(400, "No se puede editar un flow publicado")

    if req.name is not None:
        flow.name = req.name
    if req.flow_json is not None:
        flow.flow_json = req.flow_json
    if req.endpoint_uri is not None:
        flow.endpoint_uri = req.endpoint_uri
    if req.mode is not None:
        flow.mode = req.mode
    if req.routing_rules_json is not None:
        flow.routing_rules_json = req.routing_rules_json
    if req.data_handler is not None:
        flow.data_handler = req.data_handler

    db.commit()
    db.refresh(flow)
    return WhatsAppFlowDetailOut.model_validate(flow)


@router.delete("/{flow_id}", status_code=204)
def delete_flow(
    flow_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "delete")
    flow = db.get(WhatsAppFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404, "Flow no encontrado")

    if flow.meta_flow_id and flow.status != "deprecated":
        try:
            client = get_flows_client(db.get(Channel, flow.channel_id))
            client.delete_flow(flow.meta_flow_id)
        except Exception:
            pass

    db.delete(flow)
    db.commit()


@router.post("/{flow_id}/validate", response_model=FlowValidationResult)
def validate_flow_endpoint(
    flow_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "view")
    flow = db.get(WhatsAppFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404, "Flow no encontrado")
    if not flow.flow_json:
        raise HTTPException(400, "El flow no tiene JSON definido")

    try:
        flow_data = json.loads(flow.flow_json)
    except json.JSONDecodeError as e:
        return FlowValidationResult(valid=False, errors=[f"JSON inválido: {e}"])

    valid, errors, warnings = validate_flow(flow_data)
    return FlowValidationResult(valid=valid, errors=errors, warnings=warnings)


@router.post("/{flow_id}/compile", response_model=WhatsAppFlowDetailOut)
def compile_flow_endpoint(
    flow_id: str,
    screens: list[dict],
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "edit")
    flow = db.get(WhatsAppFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404, "Flow no encontrado")

    from ..services.wa_flows.compiler import add_example_data
    compiled = compile_flow(screens)
    compiled = add_example_data(compiled)
    flow.flow_json = json.dumps(compiled, ensure_ascii=False)
    db.commit()
    db.refresh(flow)
    return WhatsAppFlowDetailOut.model_validate(flow)


@router.post("/{flow_id}/publish")
def publish_flow(
    flow_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "edit")
    flow = db.get(WhatsAppFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404, "Flow no encontrado")
    if not flow.flow_json:
        raise HTTPException(400, "El flow no tiene JSON definido")

    try:
        flow_data = json.loads(flow.flow_json)
    except json.JSONDecodeError as e:
        raise HTTPException(400, f"JSON inválido: {e}")

    valid, errors, _ = validate_flow(flow_data)
    if not valid:
        raise HTTPException(400, detail={"message": "Flow inválido", "errors": errors})

    channel = db.get(Channel, flow.channel_id)
    client = get_flows_client(channel)

    if not flow.meta_flow_id:
        result = client.create_flow(flow.name)
        flow.meta_flow_id = str(result["id"])

    client.upload_flow_json(flow.meta_flow_id, flow_data)

    if flow.endpoint_uri:
        if not flow.rsa_private_key_encrypted:
            existing = db.scalar(
                select(WhatsAppFlow).where(
                    WhatsAppFlow.channel_id == flow.channel_id,
                    WhatsAppFlow.rsa_private_key_encrypted.isnot(None),
                    WhatsAppFlow.id != flow.id,
                )
            )
            if existing:
                flow.rsa_private_key_encrypted = existing.rsa_private_key_encrypted
                flow.rsa_public_key = existing.rsa_public_key
            else:
                private_pem, public_pem = generate_rsa_keypair()
                flow.rsa_private_key_encrypted = encrypt_credentials({"private_key": private_pem})
                flow.rsa_public_key = public_pem
            db.flush()
        client.set_flow_endpoint(flow.meta_flow_id, flow.endpoint_uri)
        from ..secrets import decrypt_credentials
        creds = decrypt_credentials(channel.credentials_encrypted)
        phone_number_id = creds.get("phone_number_id", "")
        if not phone_number_id:
            raise HTTPException(400, "El canal WhatsApp no tiene phone_number_id configurado")
        client.upload_public_key(phone_number_id, flow.rsa_public_key)

    db.commit()

    try:
        client.publish_flow(flow.meta_flow_id)
    except Exception as exc:
        error_detail = str(exc)
        try:
            error_detail = exc.response.text
        except Exception:
            pass
        raise HTTPException(502, detail=f"Meta rechazó la publicación: {error_detail}")
    flow.status = "published"
    db.commit()

    return {"status": "published", "meta_flow_id": flow.meta_flow_id}


@router.post("/{flow_id}/generate-keys")
def generate_flow_keys(
    flow_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_permission(user, "conversations", "edit")
    flow = db.get(WhatsAppFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404, "Flow no encontrado")

    private_pem, public_pem = generate_rsa_keypair()
    encrypted_key = encrypt_credentials({"private_key": private_pem})
    siblings = db.scalars(
        select(WhatsAppFlow).where(WhatsAppFlow.channel_id == flow.channel_id)
    ).all()
    for sibling in siblings:
        sibling.rsa_private_key_encrypted = encrypted_key
        sibling.rsa_public_key = public_pem
    db.commit()

    channel = db.get(Channel, flow.channel_id)
    if channel:
        try:
            creds = decrypt_credentials(channel.credentials_encrypted)
            phone_number_id = creds.get("phone_number_id", "")
            if phone_number_id:
                client = get_flows_client(channel)
                client.upload_public_key(phone_number_id, public_pem)
        except Exception:
            logger.exception("Failed to upload public key to Meta (keys saved locally)")

    return {"public_key": public_pem}


@router.post("/{flow_id}/sync-keys-to-meta")
def sync_keys_to_meta(
    flow_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload the current RSA public key to Meta for this flow's channel."""
    require_permission(user, "conversations", "edit")
    flow = db.get(WhatsAppFlow, flow_id)
    if not flow or flow.tenant_id != user.tenant_id:
        raise HTTPException(404, "Flow no encontrado")
    if not flow.rsa_public_key:
        raise HTTPException(400, "No hay clave RSA configurada")

    channel = db.get(Channel, flow.channel_id)
    if not channel:
        raise HTTPException(404, "Canal no encontrado")

    creds = decrypt_credentials(channel.credentials_encrypted)
    phone_number_id = creds.get("phone_number_id", "")
    if not phone_number_id:
        raise HTTPException(400, "Canal sin phone_number_id")

    client = get_flows_client(channel)
    result = client.upload_public_key(phone_number_id, flow.rsa_public_key)
    return {"ok": True, "meta_response": result}
