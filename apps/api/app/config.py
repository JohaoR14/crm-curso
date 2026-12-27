from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

# Ruta real del callback de Google (scheduling.public_router, prefijo /api/scheduling).
GOOGLE_CALLBACK_PATH = "/api/scheduling/google/callback"


class Settings(BaseSettings):
    database_url: str = "sqlite:///./crm.db"
    app_secret: str = "change-me-in-development"
    # URL pública del CRM (https://crm.tudominio.com). De aquí salen la URL del webhook
    # que se muestra en Ajustes, la URI de redirección de Google y los enlaces a /uploads.
    public_api_url: str = "http://localhost:8012"
    cors_origins: str = "http://localhost:5174"
    environment: str = "development"
    # Respaldo global de Meta: lo normal es pegar el App Secret en el panel (por canal).
    meta_app_secret: str = ""
    meta_ig_app_secret: str = ""
    meta_verify_token: str = ""
    meta_graph_url: str = "https://graph.facebook.com"
    meta_graph_version: str = "v22.0"
    redis_url: str = "redis://localhost:6379/0"
    # Vendedor IA (DeepSeek, API compatible con OpenAI). La clave se pone en el panel;
    # esta variable es solo respaldo.
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-flash"
    deepseek_base_url: str = "https://api.deepseek.com"
    ai_max_context_messages: int = 20
    ai_escalation_max_messages: int = 10
    ai_enabled: bool = True
    # Deepgram (transcripción de audios, opcional). También configurable en el panel.
    deepgram_api_key: str = ""
    # Google Calendar OAuth (respaldo; lo normal es configurarlo en el panel)
    google_client_id: str = ""
    google_client_secret: str = ""
    # Vacío = PUBLIC_API_URL + /api/scheduling/google/callback
    google_redirect_uri: str = ""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore")

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def public_base_url(self) -> str:
        return self.public_api_url.rstrip("/")

    @property
    def effective_google_redirect_uri(self) -> str:
        return self.google_redirect_uri or f"{self.public_base_url}{GOOGLE_CALLBACK_PATH}"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def check_production_secret() -> None:
    """Aborta si se intenta arrancar en producción con el secret por defecto."""
    s = get_settings()
    if s.environment == "production" and s.app_secret == "change-me-in-development":
        raise RuntimeError(
            "FATAL: app_secret sigue siendo el valor por defecto. "
            "Configura APP_SECRET en .env antes de arrancar en producción."
        )
