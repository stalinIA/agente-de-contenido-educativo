# SLVERA — Agente de Contenido Educativo 🎓🎬

Sistema de generación **automática y asíncrona** de videos educativos para
**SLVERA Education Advisor**. Convierte PDFs sobre visas de estudiante en guiones
optimizados para YouTube/Skool, y los produce con avatar de IA (HeyGen) y voz
clonada (ElevenLabs), todo gestionado desde un panel web móvil.

```
PDF → guion (10+ min) → voz clonada (ElevenLabs) → avatar (HeyGen)
    → ensamblaje 1920x1080 (ffmpeg) → validación → video final
```

---

## ✨ Qué hace (Fase 2)

| Módulo | Estado | Descripción |
|---|---|---|
| **Análisis de PDF** | ✅ Funcional | Extrae y segmenta en mínimo 5 temas |
| **Guionización** | ✅ Funcional | Guiones de 10+ min con gancho, storytelling, CTAs y marcas de tiempo. Motor de plantillas (sin claves) + Claude opcional |
| **Cola asíncrona** | ✅ Funcional | Genera videos sin bloquear la petición HTTP. SQLite + worker en hilo. Estado por ID |
| **Panel web móvil** | ✅ Funcional | Mobile-first: subir PDFs, lanzar generación, ver progreso en vivo, descargar |
| **Control de sesión** | ✅ Funcional | Máximo 2 videos/día; nunca repite un tema |
| **Notificaciones** | ✅ Funcional* | Email (SMTP) y WhatsApp (Twilio) al terminar/fallar. *Requiere configurar el canal |
| **Tendencias** | ✅ Funcional* | Google Trends + RSS oficiales, cada N horas. *Requiere egress de red |
| **Autenticación** | ✅ Funcional | API key (X-API-Key) para API y panel |
| **Ensamblaje 1920x1080** | ✅ Funcional* | ffmpeg + validación de resolución/códecs/duración. *Requiere ffmpeg (incluido en Railway) |
| **Integración HeyGen** | 🔌 Lista | Flujo completo (subir audio, generar, polling, descargar). Espera claves |
| **Integración ElevenLabs** | 🔌 Lista | TTS con voz clonada por fragmentos. Espera claves |

> **Modo simulación:** sin las claves de HeyGen/ElevenLabs, el pipeline genera el
> guion y marca el trabajo como "listo (simulación)" indicando qué falta. Así la
> cola, el panel, las notificaciones y las descargas son 100% demostrables hoy, y
> el **mismo código** produce el video real en cuanto cargas las claves.

---

## 🚀 Ejecución local

```bash
pip install -r requirements.txt
python scripts/generar_pdf_ejemplo.py     # crea pdfs/visa_canada.pdf de prueba
cp .env.example .env                       # completa las claves que tengas
uvicorn app.main:app --reload
```

- **Panel:** http://localhost:8000/panel
- **API docs:** http://localhost:8000/docs

Para desarrollo local puedes dejar `APP_API_KEY` vacía (auth desactivada).

---

## 🔌 Endpoints principales

Todos (salvo `/salud`, `/panel`, `/auth/*`) requieren la cabecera `X-API-Key`
si `APP_API_KEY` está definida.

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/salud` | Healthcheck |
| GET | `/panel` | Panel web móvil |
| GET | `/pdfs` · POST `/pdfs/subir` | Listar / subir PDFs |
| POST | `/procesar` | Vista previa de guion (síncrona, no consume cuota) |
| POST | `/trabajos` | **Encolar generación completa de un video** |
| GET | `/trabajos` · `/trabajos/{id}` | Listar / estado de trabajos |
| GET | `/trabajos/{id}/descargar` | Descargar video final o guion |
| GET | `/estado` | Cuota diaria + historial |
| GET | `/credenciales` | Qué falta para activar cada integración |
| GET | `/tendencias` · POST `/tendencias/investigar` | Tendencias detectadas / investigar ahora |
| GET | `/especificacion` · POST `/ensamblar` · GET `/validar` | Utilidades de video |

Ejemplo — encolar un video y seguir su estado:

```bash
KEY="tu-api-key"
# Encolar
curl -X POST http://localhost:8000/trabajos \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"pdf":"visa_canada.pdf","modo":"real","notificar_email":"tu@correo.com"}'
# Seguir estado
curl http://localhost:8000/trabajos -H "X-API-Key: $KEY"
```

---

## 🏗️ Decisiones de arquitectura (y por qué la más simple)

- **Cola = SQLite + worker en hilo** (no Redis/Celery). Cero infraestructura
  extra en Railway; para 2 videos/día sobra. La tabla `jobs` es la única fuente
  de verdad de la cuota diaria.
- **Panel = HTML+JS servido por FastAPI** (no framework frontend). Un solo
  archivo, sin build, mobile-first.
- **Notificaciones = email por SMTP** (canal principal, solo librería estándar);
  WhatsApp por Twilio como opción secundaria (requiere cuenta Twilio).
- **Tendencias = pytrends + RSS con `xml.etree`** (sin `feedparser`, que no
  compila sin toolchain). Planificador con hilo temporizado (no APScheduler).
- **Auth = API key** por cabecera/cookie/query (simple y suficiente para un
  despliegue de un solo usuario/equipo).

---

## ☁️ Despliegue en Railway (paso a paso)

1. **Sube el repo a GitHub** (esta rama o la que fusiones).
2. En [railway.app](https://railway.app): **New Project → Deploy from GitHub repo**.
   Railway detecta `nixpacks.toml` (Python 3.11 + **ffmpeg**) y `railway.json`
   (start command + healthcheck en `/salud`).
3. **Variables** (pestaña *Variables*) — mínimo para producción:
   - `APP_API_KEY` → **obligatoria**, cadena larga y aleatoria (protege todo).
   - `PUBLIC_BASE_URL` → tu dominio, ej. `https://tu-app.up.railway.app`.
   - Claves de integración cuando las tengas: `HEYGEN_API_KEY`, `HEYGEN_AVATAR_ID`,
     `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`.
   - Opcionales: `ANTHROPIC_API_KEY`, SMTP (`SMTP_*`, `NOTIFICAR_EMAIL`), Twilio.
4. **Volumen persistente** (importante) — pestaña *Settings → Volumes*: monta un
   volumen en `/app/data` (para la cola SQLite y el registro) y otro en
   `/app/output` (para guiones/videos). Sin volumen, se pierden al redesplegar.
5. **Networking → Generate Domain** para obtener la URL pública.
6. Verifica: `https://<tu-dominio>/salud` → `{"estado":"ok"}` y abre `/panel`.

> Render funciona igual: build `pip install -r requirements.txt`, start
> `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, añade un *Persistent Disk*
> y las mismas variables. Para ffmpeg en Render usa un Dockerfile o el buildpack
> de apt.

---

## 🔑 Qué necesito de ti para el 100%

| Variable | Dónde obtenerla | Activa |
|---|---|---|
| `APP_API_KEY` | La inventas tú (cadena larga aleatoria) | Seguridad del despliegue |
| `HEYGEN_API_KEY` + `HEYGEN_AVATAR_ID` | app.heygen.com → Settings → API | Video de avatar |
| `ELEVENLABS_API_KEY` + `ELEVENLABS_VOICE_ID` | elevenlabs.io → API Keys / GET `/v1/voices` | Voz clonada |
| `ANTHROPIC_API_KEY` (opcional) | console.anthropic.com | Guiones con IA |
| `SMTP_*` + `NOTIFICAR_EMAIL` (opcional) | Tu proveedor de correo | Avisos por email |
| `TWILIO_*` (opcional) | twilio.com | Avisos por WhatsApp |

El endpoint `GET /credenciales` y el panel muestran en todo momento qué falta.

---

## 📁 Estructura

```
app/
├── main.py              # API REST + panel (punto de entrada)
├── config.py            # Configuración (lee .env)
├── db.py                # SQLite (cola + tendencias)
├── jobs.py              # CRUD de la cola + cuota diaria
├── worker.py            # Hilo que procesa la cola
├── pipeline.py          # Orquestador: guion→audio→avatar→ensamblaje
├── auth.py              # Autenticación por API key
├── notifications.py     # Email (SMTP) + WhatsApp (Twilio)
├── scheduler.py         # Planificador de tendencias
├── web/panel.html       # Panel web mobile-first
├── modules/
│   ├── pdf_analyzer.py  # Segmentación del PDF
│   ├── script_generator.py
│   ├── session_manager.py
│   ├── video_assembler.py
│   └── trends.py        # Google Trends + RSS
└── integrations/
    ├── heygen.py        # HeyGen (avatar)
    └── elevenlabs.py    # ElevenLabs (voz)
data/                    # SQLite + registro (montar volumen en Railway)
output/                  # Guiones y videos (montar volumen en Railway)
```
