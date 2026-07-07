# SLVERA — Agente de Contenido Educativo 🎓🎬

Sistema de generación automática de videos educativos para **SLVERA Education Advisor**.
Convierte PDFs sobre visas de estudiante en guiones de video optimizados para YouTube
y Skool, listos para ser narrados por un avatar de IA (HeyGen) con voz clonada (ElevenLabs).

## Estado actual (Fase 1)

✅ **Construido y funcional hoy, sin ninguna clave de API:**

| Módulo | Descripción |
|---|---|
| Análisis de PDF | Extrae el texto y lo segmenta en mínimo 5 temas (por encabezados, con respaldo por bloques) |
| Guionización | Genera guiones de mínimo 10 minutos con gancho, storytelling, preguntas retóricas, CTA intermedio, cierre con CTA y marcas de tiempo por sección |
| Control de sesión | Máximo 2 videos por sesión/día + registro JSON persistente de temas ya procesados (nunca se repiten) |
| Especificación de salida | Video final 1920x1080, 30 fps, H.264/AAC, MP4; ensamblaje con ffmpeg y validación previa a la entrega |
| API REST | Endpoint para enviar instrucciones ("procesa el PDF de visa Canadá, genera 2 videos") |

🔌 **Preparado, pendiente de claves de API (se conectan al final):**

- Integración HeyGen (video de avatar) — esqueleto HTTP completo en `app/integrations/heygen.py`
- Integración ElevenLabs (voz clonada) — esqueleto HTTP completo en `app/integrations/elevenlabs.py`
- Guionización con Claude (opcional, mejora la calidad narrativa) — `ANTHROPIC_API_KEY`

Cada respuesta de la API incluye un bloque `credenciales` que indica **exactamente**
qué falta para activar la integración completa.

## Ejecución local

```bash
# 1. Instalar dependencias
pip install -r requirements.txt

# 2. (Opcional) crear el PDF de ejemplo para probar
python scripts/generar_pdf_ejemplo.py

# 3. Configurar variables de entorno
cp .env.example .env   # y completar las claves cuando las tengas

# 4. Arrancar la API
uvicorn app.main:app --reload
```

Documentación interactiva: http://localhost:8000/docs

### Uso típico

```bash
# ¿Qué PDFs hay disponibles?
curl http://localhost:8000/pdfs

# "Procesa el PDF de visa Canadá, genera 2 videos"
curl -X POST http://localhost:8000/procesar \
  -H "Content-Type: application/json" \
  -d '{"pdf": "visa_canada.pdf", "cantidad_videos": 2}'

# Estado de la sesión (cuota diaria + historial de temas procesados)
curl http://localhost:8000/estado

# ¿Qué credenciales faltan para activar el pipeline completo?
curl http://localhost:8000/credenciales
```

Los guiones generados se guardan en `output/` y también se devuelven completos
en la respuesta JSON, con marcas de tiempo por sección.

## Estructura del proyecto

```
app/
├── main.py                  # API REST (FastAPI) — punto de entrada
├── config.py                # Configuración central (lee .env)
├── modules/
│   ├── pdf_analyzer.py      # Lectura y segmentación del PDF en temas
│   ├── script_generator.py  # Guionización (plantillas + Claude opcional)
│   ├── session_manager.py   # Cuota diaria + registro de temas procesados
│   └── video_assembler.py   # Especificación 1920x1080, ensamblaje y validación
├── integrations/
│   ├── heygen.py            # Esqueleto API HeyGen (avatar)
│   └── elevenlabs.py        # Esqueleto API ElevenLabs (voz clonada)
pdfs/                        # PDFs de entrada
data/                        # Registro de sesión (JSON, se crea solo)
output/                      # Guiones y videos generados
scripts/generar_pdf_ejemplo.py
```

## Despliegue en la nube

### Opción A: Railway (recomendada por simplicidad)

1. Sube este repositorio a GitHub.
2. En [railway.app](https://railway.app): **New Project → Deploy from GitHub repo** y selecciona el repo.
3. Railway detecta Python automáticamente (usa `requirements.txt` y el `Procfile`).
4. En la pestaña **Variables**, añade las claves del `.env.example`
   (`HEYGEN_API_KEY`, `HEYGEN_AVATAR_ID`, `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`,
   y opcionalmente `ANTHROPIC_API_KEY`).
5. En **Settings → Networking**, genera un dominio público.
6. Verifica: `https://<tu-dominio>/salud` debe responder `{"estado": "ok"}`.

Para el ensamblaje de video (ffmpeg), añade un archivo `nixpacks.toml`:

```toml
[phases.setup]
nixPkgs = ["python311", "ffmpeg"]
```

### Opción B: Render

1. Sube el repositorio a GitHub.
2. En [render.com](https://render.com): **New → Web Service**, conecta el repo.
3. Configuración:
   - **Build command:** `pip install -r requirements.txt`
   - **Start command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. En **Environment**, añade las mismas variables del `.env.example`.
5. Despliega y verifica `https://<tu-servicio>.onrender.com/salud`.

> ⚠️ **Persistencia:** el registro de sesión (`data/registro_sesion.json`) vive en el
> sistema de archivos. En Railway añade un **Volume** montado en `/app/data` (y otro en
> `/app/output` si quieres conservar los guiones); en Render usa un **Persistent Disk**.
> Sin volumen, el historial se reinicia con cada redespliegue.

## Pipeline completo (cuando entregues las claves)

```
PDF → Análisis → Guion (10+ min) → ElevenLabs (audio voz clonada)
                                 → HeyGen (video avatar sincronizado con ese audio)
                                 → Ensamblaje + validación 1920x1080 → Video final
```

## Credenciales necesarias para activar el 100%

| Variable | Dónde obtenerla | Obligatoria |
|---|---|---|
| `HEYGEN_API_KEY` | app.heygen.com → Settings → API | ✅ |
| `HEYGEN_AVATAR_ID` | ID de tu avatar en HeyGen | ✅ |
| `ELEVENLABS_API_KEY` | elevenlabs.io → Profile → API Keys | ✅ |
| `ELEVENLABS_VOICE_ID` | ID de tu voz clonada (endpoint `/v1/voices`) | ✅ |
| `ANTHROPIC_API_KEY` | console.anthropic.com | Opcional (mejora los guiones) |
