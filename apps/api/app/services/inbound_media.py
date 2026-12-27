"""Guarda en el servidor los adjuntos que llegan por Instagram y Messenger.

WhatsApp entrega un ID de medio que se puede pedir a Graph cuando se quiera; Instagram y Messenger
entregan una URL de la CDN de Meta que caduca. Por eso el archivo se descarga apenas llega y se
guarda en uploads/inbound con un nombre aleatorio. El panel lo pide igual que en WhatsApp
(GET /api/conversations/media/{message_id}), que lo lee con MetaAdapter.download_media."""
import logging
import mimetypes
import secrets
import httpx
from ..channel_adapters import LOCAL_MEDIA_PREFIX, UPLOAD_DIR, is_meta_cdn_url

logger = logging.getLogger(__name__)

MAX_MEDIA_BYTES = 25 * 1024 * 1024  # Meta limita los adjuntos a 25 MB
INBOUND_SUBDIR = "inbound"


def store_inbound_media(url: str) -> tuple[str, str] | None:
    """Descarga `url` y la guarda. Devuelve (media_id "local:inbound/<archivo>", content_type)
    o None si no se pudo (el mensaje se guarda igual, con la URL como respaldo)."""
    if not is_meta_cdn_url(url):
        logger.warning("Adjunto ignorado: la URL no es de la CDN de Meta")
        return None
    try:
        with httpx.stream("GET", url, timeout=30, follow_redirects=True) as resp:
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "application/octet-stream").split(";")[0].strip()
            chunks: list[bytes] = []
            total = 0
            for chunk in resp.iter_bytes():
                total += len(chunk)
                if total > MAX_MEDIA_BYTES:
                    logger.warning("Adjunto de más de %d bytes: no se guarda", MAX_MEDIA_BYTES)
                    return None
                chunks.append(chunk)
    except Exception:
        logger.exception("No se pudo descargar un adjunto de Instagram/Messenger")
        return None
    ext = mimetypes.guess_extension(content_type) or ".bin"
    folder = UPLOAD_DIR / INBOUND_SUBDIR
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_urlsafe(24)}{ext}"
    (folder / name).write_bytes(b"".join(chunks))
    (folder / f"{name}.type").write_text(content_type)
    return f"{LOCAL_MEDIA_PREFIX}{INBOUND_SUBDIR}/{name}", content_type
