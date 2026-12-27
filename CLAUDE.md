# CLAUDE.md

Instrucciones para Claude Code en este repositorio. Léelas antes de cambiar algo.

## Qué es este proyecto

Un CRM propio para WhatsApp, Instagram y Messenger, con un agente Vendedor IA (DeepSeek), agenda con Google Calendar, automatizaciones y Flujos de WhatsApp. Es el proyecto del curso "Tu propio CRM con IA": quien lo usa suele ser un alumno que lo instala en su propio VPS y no es programador.

## Reglas de trabajo

- **Habla en español**, claro y sin jerga. Si usas un término técnico, explícalo en una frase.
- **No subas nada a GitHub** (`git push`) ni abras pull requests sin que la persona lo pida.
- **Nunca escribas claves** (tokens de Meta, API key de DeepSeek, `APP_SECRET`, contraseñas) en el código, en commits ni en mensajes. Viven en `.env` o se pegan en el panel, en **Configuración**.
- **No borres datos** de la base de datos ni volúmenes de Docker (`docker compose down -v`) sin confirmar antes. Antes de un cambio riesgoso en el servidor, sugiere `./scripts/respaldo.sh`.
- Mantén el `.env` con solo tres líneas: `CRM_DOMAIN`, `APP_SECRET` y `POSTGRES_PASSWORD`. Todo lo demás se configura desde el panel.
- Cambios pequeños y enfocados. No reescribas módulos enteros ni cambies el stack sin que lo pidan.
- Después de cambiar código, corre las pruebas (ver abajo) y di el resultado tal cual.

## Estructura

| Carpeta | Qué hay |
|---|---|
| `apps/api/app/routers/` | Endpoints de la API (FastAPI): conversaciones, contactos, webhooks de Meta, ajustes, agenda, automatizaciones, plantillas |
| `apps/api/app/services/` | Lógica: `ai_responder.py` (Vendedor IA con DeepSeek), `scheduling.py` y `google_calendar.py` (agenda), `flow_engine/` (automatizaciones), `wa_flows/` (Flujos de WhatsApp), `instagram_token.py`, `templates.py` |
| `apps/api/app/channel_adapters.py` | Envío y recepción por WhatsApp, Instagram y Messenger |
| `apps/api/app/worker.py` | Tareas en segundo plano (Dramatiq + Redis) |
| `apps/api/migrations/versions/` | Migraciones de Alembic (se aplican solas al arrancar) |
| `apps/api/tests/` | Pruebas con pytest (usan SQLite en memoria) |
| `apps/web/src/features/` | Panel en React + TypeScript, una carpeta por sección |
| `scripts/` | `respaldo.sh` y `restaurar.sh` |
| `Caddyfile`, `docker-compose.yml` | Producción: Caddy (HTTPS), Postgres 16, Redis, API, worker y panel |

## Comandos

```bash
# Pruebas de la API (desde apps/api, con el entorno virtual activado)
pip install -r requirements.txt pytest
python -m pytest -q

# Revisar que el panel compila (desde apps/web)
npm install
npm run build

# Producción, en el servidor
docker compose up -d --build
docker compose ps
docker compose logs --tail=50 caddy api worker
```

Desarrollo local: la API corre en el puerto 8010 con SQLite y el panel en el 5174 (ver `README.md`).

## Cosas que hay que saber

- **Multiempresa:** cada tabla tiene `tenant_id`. Toda consulta nueva debe filtrar por la empresa del usuario. `tests/test_tenant_isolation.py` lo verifica.
- **Migraciones:** si cambias un modelo en `app/models`, crea una migración nueva en `apps/api/migrations/versions/` con el número siguiente. No edites las que ya existen.
- **DeepSeek:** se usa con el cliente de `openai` apuntando a `settings.deepseek_base_url`. La API key se guarda cifrada por empresa (`services/api_keys.py`), no en `.env`.
- **Meta:** la ventana de 24 horas de WhatsApp manda. Fuera de ella solo se puede escribir con plantillas aprobadas.
- **Google Calendar** necesita un ID de cliente OAuth y un dominio propio (no funciona con DuckDNS).
- **Tiempo real:** el panel recibe eventos por `/api/events` (SSE). Caddy no comprime esa ruta a propósito.
- **Zonas horarias:** la agenda guarda en UTC y muestra en la zona de la empresa (`services/timezones.py`, `features/scheduling/tz.ts`).

## Si algo falla en el servidor

1. `docker compose ps`: ¿están todos los servicios en `running`?
2. `docker compose logs --tail=100 api worker`: busca el error.
3. Si es el certificado HTTPS: revisa que el dominio apunte a la IP del servidor y que los puertos 80 y 443 estén abiertos (`docker compose logs caddy`).
4. Explica la causa en palabras simples y propone el arreglo antes de aplicarlo.
