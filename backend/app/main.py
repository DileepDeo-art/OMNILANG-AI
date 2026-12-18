from contextlib import asynccontextmanager
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.config import get_settings
from app.database import init_db
from app.routes import (
    auth_router,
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
from app.services.speech_to_text_service import (
    get_stt_diagnostics,
    initialize_stt_provider,
)
from app.utils.http_client import close_http_client, init_http_client

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    await init_http_client()
    await cache_service.init(settings)
    initialize_stt_provider(get_settings())
    yield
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
    return {
        "status": "healthy",
        "service": current_settings.APP_NAME,
        "version": current_settings.APP_VERSION,
        "translation_provider": current_settings.TRANSLATION_PROVIDER,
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
