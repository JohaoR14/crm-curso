"""Utilities for Click-to-WhatsApp (CTWA) ad referral handling.

Meta adjunta un objeto `referral` al primer mensaje cuando el cliente llega desde
un anuncio. Se guarda en el metadata del mensaje y sirve para:
- disparar automatizaciones con trigger `ad_referral` (ver flow_engine/triggers.py)
- dar contexto del anuncio al Vendedor IA.
"""

from __future__ import annotations


def extract_ad_id_from_referral(referral: dict | None) -> str | None:
    if not referral or referral.get("source_type") != "ad":
        return None
    return referral.get("source_id") or None


def build_referral_context(referral: dict | None) -> str:
    """Texto corto con lo que decía el anuncio del que vino el cliente."""
    if not referral or referral.get("source_type") != "ad":
        return ""
    lines = ["El cliente llegó desde un anuncio de Click-to-WhatsApp."]
    if referral.get("headline"):
        lines.append(f"Título del anuncio: {referral['headline']}")
    if referral.get("body"):
        lines.append(f"Texto del anuncio: {referral['body']}")
    return "\n".join(lines)
