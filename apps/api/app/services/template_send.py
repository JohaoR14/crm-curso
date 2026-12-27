"""Envío de plantillas de WhatsApp (fuera de la ventana de 24 h).

Formato de la Cloud API (documentación oficial de Meta, "Template fundamentals"
y "Template components"):

    {"type": "template",
     "template": {"name": "...", "language": {"code": "es"},
                  "components": [
                    {"type": "header", "parameters": [{"type": "text", "text": "..."}]},
                    {"type": "header", "parameters": [{"type": "image", "image": {"link": "https://..."}}]},
                    {"type": "body", "parameters": [{"type": "text", "text": "..."}]},
                    {"type": "button", "sub_type": "url", "index": "0",
                     "parameters": [{"type": "text", "text": "sufijo"}]}]}}

- Parámetros posicionales ({{1}}, {{2}}): van en el orden en que aparecen.
- Parámetros con nombre ({{nombre}}): cada uno lleva además "parameter_name".

Los valores que llena la persona (o la automatización) se guardan en un dict
plano con estas claves:  ``header.<var>``, ``header_media`` (URL del archivo
para encabezados de imagen/video/documento), ``body.<var>`` y ``button.<índice>``.
"""
from __future__ import annotations

import json
import re
from typing import Any

from fastapi import HTTPException

from ..models import MessageTemplate

VAR_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
MEDIA_FORMATS = {"IMAGE": "image", "VIDEO": "video", "DOCUMENT": "document"}


def _vars(text: str | None) -> list[str]:
    seen: list[str] = []
    for name in VAR_RE.findall(text or ""):
        if name not in seen:
            seen.append(name)
    return seen


def _components(template: MessageTemplate) -> list[dict[str, Any]]:
    try:
        data = json.loads(template.components_json or "[]")
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


def _examples(component: dict[str, Any], kind: str) -> dict[str, str]:
    """Ejemplos que Meta guarda con la plantilla, para usarlos como pista."""
    example = component.get("example") or {}
    out: dict[str, str] = {}
    named = example.get(f"{kind}_text_named_params") or []
    for item in named:
        if isinstance(item, dict) and item.get("param_name"):
            out[item["param_name"]] = str(item.get("example", ""))
    positional = example.get(f"{kind}_text") or []
    if positional and isinstance(positional[0], list):
        positional = positional[0]
    for i, value in enumerate(positional, start=1):
        out.setdefault(str(i), str(value))
    return out


def template_fields(template: MessageTemplate) -> list[dict[str, Any]]:
    """Campos que hay que llenar para enviar la plantilla."""
    fields: list[dict[str, Any]] = []
    for comp in _components(template):
        ctype = str(comp.get("type", "")).upper()
        if ctype == "HEADER":
            fmt = str(comp.get("format", "TEXT")).upper()
            if fmt in MEDIA_FORMATS:
                fields.append({"key": "header_media", "label": f"Encabezado: enlace del archivo ({MEDIA_FORMATS[fmt]})", "example": "https://..."})
            elif fmt == "TEXT":
                ex = _examples(comp, "header")
                for name in _vars(comp.get("text")):
                    fields.append({"key": f"header.{name}", "label": f"Encabezado {{{{{name}}}}}", "example": ex.get(name, "")})
        elif ctype == "BODY":
            ex = _examples(comp, "body")
            for name in _vars(comp.get("text")):
                fields.append({"key": f"body.{name}", "label": f"Mensaje {{{{{name}}}}}", "example": ex.get(name, "")})
        elif ctype == "BUTTONS":
            for idx, btn in enumerate(comp.get("buttons") or []):
                btype = str(btn.get("type", "")).upper()
                if btype == "URL" and _vars(btn.get("url")):
                    fields.append({"key": f"button.{idx}", "label": f"Botón «{btn.get('text', idx)}»: final del enlace", "example": ""})
                elif btype == "COPY_CODE":
                    fields.append({"key": f"button.{idx}", "label": f"Botón «{btn.get('text', 'Copiar código')}»: código", "example": str(btn.get("example", "")) if not isinstance(btn.get("example"), list) else str((btn.get("example") or [""])[0])})
    return fields


def template_body_text(template: MessageTemplate) -> str:
    for comp in _components(template):
        if str(comp.get("type", "")).upper() == "BODY":
            return str(comp.get("text", ""))
    return ""


def _text_param(name: str, value: str) -> dict[str, Any]:
    param: dict[str, Any] = {"type": "text", "text": value}
    if not name.isdigit():
        param["parameter_name"] = name
    return param


def build_components(template: MessageTemplate, values: dict[str, str]) -> list[dict[str, Any]]:
    """Arma ``components`` para la Cloud API. Lanza 422 si falta un valor."""
    values = {k: ("" if v is None else str(v)).strip() for k, v in (values or {}).items()}
    missing: list[str] = [f["label"] for f in template_fields(template) if not values.get(f["key"])]
    if missing:
        raise HTTPException(422, "Faltan datos de la plantilla: " + ", ".join(missing))

    out: list[dict[str, Any]] = []
    for comp in _components(template):
        ctype = str(comp.get("type", "")).upper()
        if ctype == "HEADER":
            fmt = str(comp.get("format", "TEXT")).upper()
            if fmt in MEDIA_FORMATS:
                media = MEDIA_FORMATS[fmt]
                out.append({"type": "header", "parameters": [{"type": media, media: {"link": values["header_media"]}}]})
            elif fmt == "TEXT":
                names = _vars(comp.get("text"))
                if names:
                    out.append({"type": "header", "parameters": [_text_param(n, values[f"header.{n}"]) for n in names]})
            else:
                raise HTTPException(422, f"Encabezado de tipo {fmt} no soportado")
        elif ctype == "BODY":
            names = _vars(comp.get("text"))
            if names:
                out.append({"type": "body", "parameters": [_text_param(n, values[f"body.{n}"]) for n in names]})
        elif ctype == "BUTTONS":
            for idx, btn in enumerate(comp.get("buttons") or []):
                btype = str(btn.get("type", "")).upper()
                if btype == "URL":
                    names = _vars(btn.get("url"))
                    if names:
                        out.append({"type": "button", "sub_type": "url", "index": str(idx),
                                    "parameters": [_text_param(names[0], values[f"button.{idx}"])]})
                elif btype == "COPY_CODE":
                    out.append({"type": "button", "sub_type": "copy_code", "index": str(idx),
                                "parameters": [{"type": "coupon_code", "coupon_code": values[f"button.{idx}"]}]})
    return out


def render_body(template: MessageTemplate, values: dict[str, str]) -> str:
    """Texto legible de lo que se envió (para mostrarlo en el chat)."""
    body = template_body_text(template)

    def repl(m: re.Match) -> str:
        return str(values.get(f"body.{m.group(1)}", m.group(0)))

    text = VAR_RE.sub(repl, body)
    return text or f"[Plantilla {template.name}]"


def fill_placeholders(values: dict[str, str], state: dict[str, Any]) -> dict[str, str]:
    """Reemplaza {{variable}} de la automatización dentro de los valores."""
    out: dict[str, str] = {}
    for key, val in (values or {}).items():
        text = "" if val is None else str(val)
        for skey, sval in state.items():
            text = text.replace(f"{{{{{skey}}}}}", str(sval))
        out[key] = text
    return out


def send_template_message(db, conversation, template: MessageTemplate, values: dict[str, str], *, sender_label: str, tenant_id: str):
    """Envía la plantilla y guarda el mensaje. Devuelve el Message guardado.

    Lanza HTTPException (422/502) con un mensaje claro si algo falla."""
    from ..config import get_settings
    from ..models import Message
    from .conversations import adapter_for, get_recipient_id

    if conversation.channel.type != "whatsapp":
        raise HTTPException(422, "Las plantillas solo se pueden enviar por WhatsApp")
    if str(template.status).upper() != "APPROVED":
        raise HTTPException(422, "La plantilla no está aprobada por Meta")
    components = build_components(template, values)
    adapter = adapter_for(conversation.channel)
    content = render_body(template, values)
    message = Message(
        tenant_id=tenant_id,
        conversation_id=conversation.id,
        direction="outbound",
        message_type="template",
        message_subtype="template",
        content=content,
        metadata_json=json.dumps({"template_name": template.name, "language": template.language, "template_id": template.id}),
        status="queued",
        sender_label=sender_label,
        is_ai=False,
    )
    db.add(message)
    db.flush()
    if not adapter.access_token and get_settings().environment == "development":
        message.status = "sent"
    else:
        recipient = get_recipient_id(db, conversation.contact_id, "whatsapp") or conversation.contact.external_id
        try:
            message.external_id = adapter.send_template(recipient, template.name, template.language, components=components or None)
            message.status = "sent"
        except Exception as exc:
            message.status = "failed"
            db.commit()
            raise HTTPException(502, f"Meta rechazó la plantilla: {str(exc)[:300]}")
    conversation.last_message_preview = content[:500]
    db.commit()
    db.refresh(message)
    return message
