import logging
import httpx

logger = logging.getLogger(__name__)

DEEPGRAM_URL = "https://api.deepgram.com/v1/listen"


def transcribe_audio(audio_bytes: bytes, content_type: str, tenant_id: str | None = None) -> str | None:
    """Send audio to Deepgram and return the transcript, or None on failure.

    La clave sale del panel (Ajustes > IA) o, si no hay, de DEEPGRAM_API_KEY. Sin clave
    no se transcribe (la transcripción es opcional)."""
    from .api_keys import get_api_key
    api_key = get_api_key(None, tenant_id, "deepgram")
    if not api_key:
        return None
    try:
        resp = httpx.post(
            DEEPGRAM_URL,
            params={"model": "nova-3", "language": "es", "smart_format": "true", "punctuate": "true"},
            headers={
                "Authorization": f"Token {api_key}",
                "Content-Type": content_type,
            },
            content=audio_bytes,
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        transcript = data["results"]["channels"][0]["alternatives"][0]["transcript"]
        if transcript:
            logger.info("Deepgram transcription OK (%d chars)", len(transcript))
            return transcript
        return None
    except Exception:
        logger.exception("Deepgram transcription failed")
        return None
