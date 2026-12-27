"""Encrypted endpoint for dynamic WhatsApp Flows.

Receives RSA+AES-GCM encrypted requests from Meta, decrypts them,
identifies the flow via flow_token, routes to its declared data_handler,
then encrypts and returns the response.

Endpoint: POST /api/wa-flow-endpoint/{channel_id}
"""
import json
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Channel, WhatsAppFlow
from ..services.wa_flows.crypto import decrypt_request, encrypt_response
from ..services.wa_flows.data_handlers import get_handler
from ..services.wa_flows.routing import evaluate_rules

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/wa-flow-endpoint", tags=["wa-flow-endpoint"])


@router.post("/{channel_id}")
async def flow_endpoint(channel_id: str, request: Request, db: Session = Depends(get_db)):
    start = time.monotonic()
    raw_body = await request.body()

    channel = db.get(Channel, channel_id)
    if not channel:
        raise HTTPException(404, "Channel not found")

    try:
        body_json = json.loads(raw_body.decode())
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid JSON")

    encrypted_flow_data = body_json.get("encrypted_flow_data")
    encrypted_aes_key = body_json.get("encrypted_aes_key")
    initial_vector = body_json.get("initial_vector")

    if not encrypted_flow_data:
        if body_json.get("action") == "ping":
            return {"data": {"status": "active"}}
        raise HTTPException(400, "Missing encrypted_flow_data")

    if not encrypted_aes_key or not initial_vector:
        raise HTTPException(400, "Missing encrypted_aes_key or initial_vector")

    # --- Step 1: Decrypt ---
    # All flows on the same channel share one RSA key pair.
    # Pick any flow's key to decrypt (they're all the same).
    decrypted_data, aes_key, iv = _decrypt_for_channel(db, channel_id, encrypted_aes_key, encrypted_flow_data, initial_vector)

    action = decrypted_data.get("action", "")
    flow_token = decrypted_data.get("flow_token", "")
    screen = decrypted_data.get("screen")
    data = decrypted_data.get("data", {})

    # --- Step 2: Identify the WA Flow via flow_token ---
    # flow_token format: "{wa_flow_id}:{execution_id}" (set by SendFlowHandler)
    wa_flow = _resolve_flow(db, channel_id, flow_token, body_json.get("flow_id"))

    logger.info("Flow endpoint: wa_flow=%s (%s) action=%s screen=%s",
                wa_flow.id if wa_flow else "unknown", wa_flow.name if wa_flow else "?", action, screen)

    # --- Step 3: Route to handler based on action ---
    if action == "ping":
        response_data = _build_response(screen or "SUCCESS", {"status": "active"})

    elif action == "INIT":
        response_data = _handle_init(flow_token, screen)

    elif action == "data_exchange":
        response_data = _handle_data_exchange(db, channel.tenant_id, wa_flow, flow_token, data, screen)

    elif action == "BACK":
        response_data = _build_response(
            decrypted_data.get("screen") or "WELCOME",
            {"flow_token": flow_token},
        )
    else:
        response_data = _build_response("ERROR", {"error": f"Unknown action: {action}"})

    logger.info("Flow endpoint response: screen=%s", response_data.get("screen"))

    try:
        encrypted_response = encrypt_response(response_data, aes_key, iv)
    except Exception:
        logger.exception("Failed to encrypt flow response")
        raise HTTPException(500, "Encryption failed")

    elapsed = (time.monotonic() - start) * 1000
    logger.info("Flow endpoint responded in %.0fms", elapsed)

    return Response(content=encrypted_response, media_type="text/plain")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _decrypt_for_channel(db: Session, channel_id: str, enc_aes_key: str, enc_data: str, iv_str: str):
    """Decrypt using the channel's shared RSA key (stored on any flow)."""
    flow_with_key = db.scalar(
        select(WhatsAppFlow).where(
            WhatsAppFlow.channel_id == channel_id,
            WhatsAppFlow.rsa_private_key_encrypted.isnot(None),
        )
    )
    if not flow_with_key:
        raise HTTPException(500, "No encryption key configured for this channel")

    private_key_pem = _get_private_key(flow_with_key)
    try:
        return decrypt_request(enc_aes_key, enc_data, iv_str, private_key_pem)
    except Exception:
        logger.exception("Failed to decrypt flow request for channel %s", channel_id)
        raise HTTPException(422, "Decryption failed")


def _resolve_flow(db: Session, channel_id: str, flow_token: str, flow_id_meta: str | None) -> WhatsAppFlow | None:
    """Identify the WA Flow deterministically.

    Priority:
    1. flow_token contains the wa_flow_id (new format: "{wa_flow_id}:{exec_id}")
    2. Meta sent flow_id in the unencrypted body
    3. Old flow_token format "exec_{exec_id}" — trace back via execution node config
    """
    # New format: "{wa_flow_id}:{exec_id}"
    if flow_token and ":" in flow_token:
        wa_flow_id = flow_token.split(":", 1)[0]
        flow = db.get(WhatsAppFlow, wa_flow_id)
        if flow and flow.channel_id == channel_id:
            return flow

    # Meta provided flow_id
    if flow_id_meta:
        flow = db.scalar(
            select(WhatsAppFlow).where(
                WhatsAppFlow.channel_id == channel_id,
                WhatsAppFlow.meta_flow_id == str(flow_id_meta),
            )
        )
        if flow:
            return flow

    # Old format: "exec_{execution_id}" — look up the execution's send_flow node
    if flow_token and flow_token.startswith("exec_"):
        from ..models import FlowExecution, ConversationFlowNode
        exec_id = flow_token[5:]
        execution = db.get(FlowExecution, exec_id)
        if execution and execution.current_node_id:
            node = db.get(ConversationFlowNode, execution.current_node_id)
            if node and node.config_json:
                import json as _json
                try:
                    config = _json.loads(node.config_json)
                    wa_flow_id = config.get("wa_flow_id")
                    if wa_flow_id:
                        flow = db.get(WhatsAppFlow, wa_flow_id)
                        if flow and flow.channel_id == channel_id:
                            return flow
                except (ValueError, TypeError):
                    pass

    return None


def _handle_init(flow_token: str, screen: str | None) -> dict:
    """Handle INIT action: return the first screen. No data handlers here —
    INIT only needs the flow_token; dynamic data comes via data_exchange."""
    return _build_response(screen or "WELCOME", {"flow_token": flow_token})


def _handle_data_exchange(db: Session, tenant_id: str, wa_flow: WhatsAppFlow | None, flow_token: str, data: dict, screen: str | None) -> dict:
    """Handle data_exchange: route to the flow's declared handler."""
    handler_data: dict = {}
    next_screen = screen or "RESULT"

    if wa_flow and wa_flow.routing_rules_json:
        routed_screen, route_data = evaluate_rules(wa_flow.routing_rules_json, data)
        if routed_screen:
            return _build_response(routed_screen, {"flow_token": flow_token, **route_data})

    if wa_flow and wa_flow.data_handler:
        handler = get_handler(wa_flow.data_handler)
        if handler:
            handler_data = handler(db, tenant_id, data)
            next_screen = handler_data.pop("_next_screen", None) or next_screen

    return _build_response(next_screen, {"flow_token": flow_token, **handler_data})


def _get_private_key(wa_flow: WhatsAppFlow) -> str:
    from ..secrets import decrypt_credentials as dec
    raw = wa_flow.rsa_private_key_encrypted
    if not raw:
        raise ValueError("No private key")
    try:
        creds = dec(raw)
        return creds.get("private_key") or creds.get("key") or raw
    except Exception:
        return raw


def _build_response(screen: str, data: dict) -> dict:
    return {"version": "3.0", "screen": screen, "data": data}
