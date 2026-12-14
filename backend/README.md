# OMNILANG AI — FastAPI Backend

Modular FastAPI backend for authentication, multilingual translation, private user history, glossary management, language metadata, and OCR image extraction.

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
│   └── utils/
├── tests/
│   └── test_api.py
├── requirements.txt
├── .env.example
└── README.md
```

## Setup

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

Interactive Swagger docs: `http://127.0.0.1:8000/docs`

## Environment Variables

- `DATABASE_URL`: SQLAlchemy connection string (defaults to SQLite `omnilang.db`)
- `JWT_SECRET_KEY`: Secret key for signing HS256 JWT access tokens
- `CORS_ORIGINS`: Comma-separated allowed frontend origins
- `TRANSLATION_PROVIDER`: `mymemory` | `libretranslate` | `google` | `deepl` | `openai`
- `OPENAI_API_KEY`, `GOOGLE_TRANSLATE_API_KEY`, `DEEPL_API_KEY`, `LIBRETRANSLATE_URL`: Provider credentials (server-side only)
- `OCR_PROVIDER`: `auto` | `tesseract` | `ocrspace` | `openai`
- `TESSERACT_CMD`, `OCR_SPACE_API_KEY`: Optional server-side OCR configuration
- `MAX_UPLOAD_SIZE_MB`: Max OCR upload size in MB (default `10`)

## Running Tests

```bash
cd backend
.venv\Scripts\pytest.exe -v
```
