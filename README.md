# CRM con agentes de IA para WhatsApp, Instagram y Messenger

Tu propio CRM, instalado en tu servidor: todos tus chats en una sola bandeja, tus contactos organizados y agentes de IA con DeepSeek que responden, califican y agendan citas.

## Qué incluye

- **Bandeja unificada** de WhatsApp, Instagram y Messenger, en tiempo real, con fotos, audios y documentos.
- **Contactos (CRM):** etiquetas, notas, embudo de ventas, línea de tiempo y segmentos.
- **Ventana de 24 horas** visible en cada chat, y **plantillas de WhatsApp** para escribir fuera de ella.
- **Agente Vendedor IA (DeepSeek):** responde con la información de tu negocio y pasa la conversación a una persona cuando hace falta.
- **Agenda con IA y Google Calendar:** el agente ofrece horarios libres y agenda solo.
- **Automatizaciones** con un constructor visual, y **Flujos de WhatsApp** (formularios dentro del chat).
- **Transcripción de audios** (opcional, con Deepgram).
- **Equipo:** usuarios con perfiles y permisos.
- **Reportes** de mensajes, contactos y equipo.

Todo se configura desde el panel: los datos de Meta, la API key de DeepSeek y Google Calendar se pegan en **Configuración**.

## Requisitos

- Un servidor VPS con **Ubuntu 24.04**, mínimo 2 vCPU y 4 GB de RAM.
- Un **dominio** apuntando a la IP del servidor (registro A, por ejemplo `crm.tudominio.com`).
  - También funciona con una dirección gratis de DuckDNS, pero así no se puede conectar Google Calendar.
- Los puertos **80 y 443** abiertos.

## Instalación

En el servidor, con Docker instalado:

```bash
git clone https://github.com/JohaoR14/crm-curso.git ~/crm
cd ~/crm
cp .env.example .env
sed -i "s|^CRM_DOMAIN=.*|CRM_DOMAIN=crm.tudominio.com|" .env
sed -i "s|^APP_SECRET=.*|APP_SECRET=$(openssl rand -hex 32)|" .env
sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 24)|" .env
docker compose up -d --build
```

Cambia `crm.tudominio.com` por tu dominio. Después abre `https://crm.tudominio.com`. La primera vez, el CRM te pide crear tu cuenta de administrador.

El certificado HTTPS lo saca y lo renueva **Caddy** automáticamente.

## Actualizar

```bash
cd ~/crm && git pull && docker compose up -d --build
```

Las migraciones de la base de datos se aplican solas al arrancar.

## Respaldos

```bash
cd ~/crm && ./scripts/respaldo.sh
```

Guarda en `respaldos/` la base de datos, los archivos subidos y el `.env` (borra los de más de 14 días). Descarga esos archivos a tu computadora de vez en cuando: tienen tus datos y tus claves.

Para restaurar uno (reemplaza los datos actuales):

```bash
cd ~/crm && ./scripts/restaurar.sh respaldos/respaldo-AAAAMMDD-HHMM.tar.gz
```

Respaldo automático todos los días a las 3:00 a. m.:

```bash
(crontab -l 2>/dev/null; echo "0 3 * * * cd $HOME/crm && mkdir -p respaldos && ./scripts/respaldo.sh >> respaldos/registro.log 2>&1") | crontab -
```

## Si algo falla

```bash
cd ~/crm && docker compose ps && docker compose logs --tail=50 caddy api
```

## Cómo está hecho

| Parte | Tecnología |
|---|---|
| API y webhooks | Python 3.12, FastAPI, SQLAlchemy, Alembic |
| Panel | React, Vite, TypeScript |
| Base de datos | PostgreSQL 16 |
| Tiempo real y tareas | Redis, Dramatiq |
| IA | DeepSeek (modelo deepseek-flash) |
| HTTPS | Caddy |

## Desarrollo local

```powershell
# API (puerto 8010)
cd apps/api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8010

# Panel (puerto 5174), en otra terminal
cd apps/web
npm install
npm run dev
```

En desarrollo la API usa SQLite. Las variables disponibles están en `apps/api/.env.example`.
