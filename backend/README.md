# OMNILANG AI — FastAPI Backend

Modular FastAPI backend for authentication, offline Argos Translate neural translation, OCR image extraction (`tesseract`), PDF/DOCX/TXT document translation, voice translation (`faster-whisper` + `edge-tts`), private history, glossary management, and model evaluation.

## Structure

```
backend/
├── app/
│   ├── main.py
│   ├── config.py
│   ├── database.py
│   ├── models/
│   ├── schemas/
│   ├── routes/
│   ├── services/
│   │   ├── model_manager.py
│   │   ├── translation_service.py
│   │   ├── language_service.py
│   │   ├── cache_service.py
│   │   ├── ocr_service.py
│   │   ├── document_service.py
│   │   ├── speech_to_text_service.py
│   │   ├── text_to_speech_service.py
│   │   └── evaluation_service.py
│   └── utils/
├── scripts/
│   └── install_argos_models.py
├── tessdata/
│   ├── eng.traineddata
│   └── hin.traineddata
├── tests/
│   └── test_api.py
├── apt.txt
├── requirements.txt
├── .env.example
└── README.md
```

## Windows Local Setup (PowerShell)

```powershell
cd c:\Users\dilee\OneDrive\Desktop\OMNILANG\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env

# Install priority Argos Translate language models (explicit setup; never downloads at startup)
.\.venv\Scripts\python.exe scripts\install_argos_models.py --all-priority

# Run backend locally
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Interactive Swagger docs: `http://127.0.0.1:8000/docs`

## Argos Model Management

```powershell
# Install specific pairs only
.\.venv\Scripts\python.exe scripts\install_argos_models.py --pairs en-hi,hi-en,en-ja,ja-en

# Install all 6 priority bidirectional pairs (en<->hi, ja, fr, de, es, zh)
.\.venv\Scripts\python.exe scripts\install_argos_models.py --all-priority
```

- **Routes & Pivoting**: Direct models take priority (`en->hi`). Cross-pairs (e.g. `hi->ja`) automatically use a verified 2-hop English pivot (`hi->en->ja`) **only** when both hop packages are installed on disk.
- **Uninstalled pairs**: Explicitly return HTTP `503` naming the missing model rather than returning fake/untranslated text.
- **RAM Protection**: `ArgosModelManager` keeps at most `ARGOS_MAX_LOADED_MODELS` CTranslate2 models in memory using reference-counted LRU eviction (so an active translation never loses its loaded model mid-request).

## Environment Variables (`backend/.env`)

- `DATABASE_URL`: PostgreSQL or SQLite SQLAlchemy URI.
- `JWT_SECRET_KEY`: **Must** be replaced with a random 32+ char secret in production.
- `CORS_ORIGINS`: Comma-separated allowed origins (e.g. `http://localhost:5173,https://omnilang-ai.vercel.app`).
- `TRANSLATION_PROVIDER`: `argos` (default offline local) | `libretranslate` | `openai` | `google` | `deepl`.
- `ARGOS_PACKAGES_DIR`: Optional directory for `.argosmodel` files (defaults to `~/.local/share/argos-translate/packages` locally, `.argos_models` on Render).
- `ARGOS_MAX_LOADED_MODELS`: Max CTranslate2 translators kept in RAM (`3` default, `2` on Render Free Tier).
- `ARGOS_INSTALL_PAIRS`: Comma-separated default pairs installed by `install_argos_models.py`.
- `TRANSLATION_CACHE_TTL_SECONDS`: Cache TTL (default `3600`).
- `TRANSLATION_MEMORY_CACHE_MAX_ENTRIES`: Bounded in-memory LRU cache capacity (`1000` default).
- `REDIS_URL`: Optional Redis URL (falls back seamlessly to bounded LRU memory cache).
- `OCR_PROVIDER`: `auto` | `tesseract` | `ocrspace` | `openai`.
- `TESSERACT_CMD`: Path to `tesseract` binary (auto-detected via `PATH` on Linux/Render).
- `STT_PROVIDER`: `faster_whisper` (default free local) | `openai` | `deepgram`.
- `STT_MODEL_SIZE`: `base` locally or `tiny` on Render Free Tier.
- `TTS_PROVIDER`: `edge` (default free neural) | `openai` | `elevenlabs`.

## Render Deployment Instructions

- Root Blueprint: `render.yaml` (`rootDir: backend`, `PYTHON_VERSION: 3.12.8`).
- System packages (`backend/apt.txt`): `tesseract-ocr`, `tesseract-ocr-eng`, `tesseract-ocr-hin`.
- Build command installs Python packages and pre-installs `en-hi,hi-en` into `backend/.argos_models` so models are baked into the build slug (surviving container restarts within a deployment, because Render's runtime filesystem is ephemeral).
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- Health check endpoint: `/api/health`.
- In Render Dashboard -> Environment, set strong `JWT_SECRET_KEY`, production `DATABASE_URL`, and `CORS_ORIGINS=https://omnilang-ai.vercel.app`.
- **Render Free Tier Resource Note**: 512 MB RAM restricts how many CTranslate2/Whisper models fit concurrently. Keep `ARGOS_MAX_LOADED_MODELS=2` and `STT_MODEL_SIZE=tiny` (and install only lightweight pairs such as `en-hi,hi-en` unless upgrading instance RAM/disk).

## Troubleshooting

- **`No installed Argos model supports '...' (HTTP 503)`**: Install the pair via `python scripts/install_argos_models.py --pairs <src>-<tgt>` and verify at `GET /api/languages/models`.
- **Romanized Hindi detection (`"Aap kaise ho?"`)**: `langdetect` does not ship a Romanized Hindi (`hi-Latn`) model; short or Romanized Hindi inputs are flagged with low reliability and fall back safely. Use Devanagari script (`हिन्दी`) or manual source selection for best results.
- **Audio HTTP 422 on Voice**: Ensure the browser sends valid WebM/WAV/MP3/OGG/M4A bytes with non-silent speech; PyAV automatically transcodes irregular containers to 16 kHz mono WAV when direct decoding fails.

## Running Tests

```powershell
cd c:\Users\dilee\OneDrive\Desktop\OMNILANG
.\backend\.venv\Scripts\pytest.exe backend\tests\test_api.py -v
```
