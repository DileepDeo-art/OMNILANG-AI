from contextlib import asynccontextmanager
import logging
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.config import get_settings
from app.database import init_db
from app.routes import (
    auth_router,
    documents_router,
    evaluation_router,
    glossary_router,
    health_router,
    history_router,
    languages_router,
    ocr_router,
    translation_router,
    user_router,
    voice_router,
    voice_sessions_router,
)
from app.services.cache_service import cache_service
from app.services.language_service import list_languages
from app.services.model_manager import model_manager
from app.services.speech_to_text_service import (
    get_stt_diagnostics,
    initialize_stt_provider,
)
from app.utils.http_client import close_http_client, init_http_client

logger = logging.getLogger("uvicorn.error")
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    current_settings = get_settings()
    if (
        current_settings.ENVIRONMENT.strip().lower() == "production"
        and (
            "dev-secret" in current_settings.JWT_SECRET_KEY
            or "replace-with" in current_settings.JWT_SECRET_KEY
            or len(current_settings.JWT_SECRET_KEY.strip()) < 24
        )
    ):
        logger.warning(
            "SECURITY WARNING: Production environment is using a default or short JWT_SECRET_KEY. Set a strong random JWT_SECRET_KEY in environment variables."
        )
    init_db()
    await init_http_client()
    await cache_service.init(current_settings)
    initialize_stt_provider(current_settings)
    if current_settings.TRANSLATION_PROVIDER.strip().lower() == "argos":
        installed = model_manager.get_installed_packages(current_settings)
        logger.info(
            "Argos Translate initialized cleanly (%d packages installed; no startup downloads).",
            len(installed),
        )
    yield
    model_manager.clear_loaded_models()
    await cache_service.close()
    await close_http_client()


app = FastAPI(
    title=settings.APP_NAME,
    description="OMNILANG AI multilingual translation, OCR, history, and glossary backend API",
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Response-Time-Ms", "X-Cache"],
)


@app.middleware("http")
async def add_response_timing_header(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Response-Time-Ms"] = f"{elapsed_ms:.2f}"
    return response


app.include_router(health_router)
app.include_router(auth_router)
app.include_router(user_router)
app.include_router(languages_router)
app.include_router(translation_router)
app.include_router(history_router)
app.include_router(glossary_router)
app.include_router(ocr_router)
app.include_router(documents_router)
app.include_router(voice_router)
app.include_router(voice_sessions_router)
app.include_router(evaluation_router)


@app.get("/", tags=["System"])
async def root():
    return {
        "status": "success",
        "application": "OMNILANG AI",
        "message": "Backend is running",
        "docs_url": "/docs",
    }


@app.get("/api/health", tags=["System"])
async def health():
    current_settings = get_settings()
    stt_diag = get_stt_diagnostics(current_settings)
    allowed_codes = [lang.code for lang in list_languages(include_auto=False)]
    argos_diag = model_manager.diagnostics(allowed_codes, current_settings)
    return {
        "status": "healthy",
        "service": current_settings.APP_NAME,
        "version": current_settings.APP_VERSION,
        "translation_provider": current_settings.TRANSLATION_PROVIDER,
        "argos_models_installed": argos_diag["installed_count"],
        "argos_routes_available": argos_diag["available_routes_count"],
        "ocr_provider": current_settings.OCR_PROVIDER,
        "stt_provider": stt_diag["stt_provider"],
        "stt_model": stt_diag["stt_model"],
        "stt_api_key_configured": stt_diag["api_key_configured"],
        "stt_configured": stt_diag["provider_initialized"],
        "stt_initialized": stt_diag["provider_initialized"],
        "tts_provider": current_settings.TTS_PROVIDER,
        "redis_cache_active": cache_service.is_enabled,
        "memory_cache_active": cache_service.is_memory_enabled,
        "translation_cache_backend": (
            "redis" if cache_service.is_enabled else "memory"
        ),
        "cache_ttl_seconds": current_settings.TRANSLATION_CACHE_TTL_SECONDS,
    }
