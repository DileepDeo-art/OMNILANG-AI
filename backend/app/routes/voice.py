import time

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.translation_history import TranslationHistory
from app.models.user import User
from app.schemas.voice import (
    SttDiagnosticsResponse,
    VoiceInfo,
    VoiceProcessResponse,
    VoicesCatalogResponse,
    VoiceSpeakJsonResponse,
    VoiceSpeakRequest,
    VoiceTranscribeResponse,
    VoiceTranslateRequest,
    VoiceTranslateResponse,
)
from app.services.speech_to_text_service import (
    get_stt_diagnostics,
    is_stt_configured,
    transcribe_upload,
)
from app.services.text_to_speech_service import (
    get_available_voices,
    is_tts_configured,
    synthesize_speech,
)
from app.services.translation_service import TranslationResult, translate_text
from app.services.voice_translation_service import process_voice_pipeline
from app.utils.dependencies import get_current_user
from app.utils.rate_limit import check_voice_rate_limit

router = APIRouter(prefix="/api/voice", tags=["Voice Translation"])


def _save_voice_text_history_sync(
    db: Session,
    *,
    user_id: int,
    source_text: str,
    result: TranslationResult,
) -> int:
    entry = TranslationHistory(
        user_id=user_id,
        source_language=result.source_language,
        target_language=result.target_language,
        detected_language=result.detected_language,
        source_text=source_text,
        translated_text=result.translated_text,
        provider=result.provider,
        source_type="voice",
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry.id


@router.get("/diagnostics", response_model=SttDiagnosticsResponse)
async def stt_diagnostics():
    return SttDiagnosticsResponse(**get_stt_diagnostics(get_settings()))


@router.get("/voices", response_model=VoicesCatalogResponse)
async def list_voices(
    _current_user: User = Depends(get_current_user),
):
    settings = get_settings()
    voices = [VoiceInfo(**item) for item in get_available_voices(settings)]
    return VoicesCatalogResponse(
        stt_provider=settings.STT_PROVIDER,
        stt_configured=is_stt_configured(settings),
        tts_provider=settings.TTS_PROVIDER,
        tts_configured=is_tts_configured(settings),
        max_audio_upload_mb=settings.MAX_AUDIO_UPLOAD_MB,
        max_recording_duration_seconds=settings.MAX_RECORDING_DURATION_SECONDS,
        voices=voices,
    )


@router.post("/transcribe", response_model=VoiceTranscribeResponse)
async def transcribe_voice(
    audio: UploadFile = File(...),
    language: str = Form(default="auto"),
    _current_user: User = Depends(check_voice_rate_limit),
):
    stt = await transcribe_upload(audio, language=language)
    return VoiceTranscribeResponse(
        text=stt.text,
        language=stt.language,
        detected_language=stt.detected_language,
        stt_provider=stt.provider,
        duration_seconds=stt.duration_seconds,
        stt_latency_ms=stt.stt_latency_ms,
        status="completed",
    )


@router.post("/translate", response_model=VoiceTranslateResponse)
async def translate_voice_text(
    payload: VoiceTranslateRequest,
    response: Response,
    current_user: User = Depends(check_voice_rate_limit),
    db: Session = Depends(get_db),
):
    started = time.perf_counter()
    clean_text = payload.text.strip()
    result = await translate_text(
        text=clean_text,
        source_language=payload.source_language,
        target_language=payload.target_language,
    )

    history_id: int | None = None
    if payload.save_to_history:
        history_id = await run_in_threadpool(
            _save_voice_text_history_sync,
            db,
            user_id=current_user.id,
            source_text=clean_text,
            result=result,
        )

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    response.headers["X-Cache"] = "HIT" if result.cache_hit else "MISS"
    return VoiceTranslateResponse(
        source_text=clean_text,
        translated_text=result.translated_text,
        source_language=result.source_language,
        target_language=result.target_language,
        detected_language=result.detected_language,
        provider=result.provider,
        cache_hit=result.cache_hit,
        translation_latency_ms=elapsed_ms,
        history_id=history_id,
    )


@router.post("/speak")
async def speak_text(
    payload: VoiceSpeakRequest,
    _current_user: User = Depends(check_voice_rate_limit),
):
    import base64

    tts = await synthesize_speech(
        text=payload.text,
        language=payload.language,
        voice=payload.voice,
    )

    if payload.response_format == "json":
        return VoiceSpeakJsonResponse(
            audio_base64=base64.b64encode(tts.audio_bytes).decode("ascii"),
            mime_type=tts.mime_type,
            voice_id=tts.voice_id,
            language=tts.language,
            tts_provider=tts.provider,
            tts_latency_ms=tts.tts_latency_ms,
        )

    return Response(
        content=tts.audio_bytes,
        media_type=tts.mime_type,
        headers={
            "X-TTS-Provider": tts.provider,
            "X-TTS-Voice": tts.voice_id,
            "X-TTS-Latency-Ms": str(tts.tts_latency_ms),
            "Content-Disposition": 'inline; filename="omnilang-speech.mp3"',
        },
    )


@router.post("/process", response_model=VoiceProcessResponse)
async def process_voice(
    response: Response,
    audio: UploadFile = File(...),
    source_language: str = Form(default="auto"),
    target_language: str = Form(default="Hindi"),
    voice: str | None = Form(default=None),
    session_id: str | None = Form(default=None),
    save_to_history: bool = Form(default=True),
    current_user: User = Depends(check_voice_rate_limit),
    db: Session = Depends(get_db),
):
    raw_bytes = await audio.read()
    result = await process_voice_pipeline(
        raw_bytes=raw_bytes,
        content_type=audio.content_type,
        filename=audio.filename,
        source_language=source_language,
        target_language=target_language,
        voice=voice,
        speaker="User",
        mode="normal",
        session_id=session_id,
        save_to_history=save_to_history,
        user_id=current_user.id,
        db=db,
    )

    response.headers["X-Cache"] = "HIT" if result.cache_hit else "MISS"
    return VoiceProcessResponse(
        original_text=result.original_text,
        translated_text=result.translated_text,
        source_language=result.source_language,
        target_language=result.target_language,
        detected_language=result.detected_language,
        audio_base64=result.audio_base64,
        audio_mime_type=result.audio_mime_type,
        voice_id=result.voice_id,
        stt_provider=result.stt_provider,
        translation_provider=result.translation_provider,
        tts_provider=result.tts_provider,
        tts_error=result.tts_error,
        cache_hit=result.cache_hit,
        stt_latency_ms=result.stt_latency_ms,
        translation_latency_ms=result.translation_latency_ms,
        tts_latency_ms=result.tts_latency_ms,
        total_latency_ms=result.total_latency_ms,
        status=result.status,
        session_id=result.session_id,
        history_id=result.history_id,
    )
