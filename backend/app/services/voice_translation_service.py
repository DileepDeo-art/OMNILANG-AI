import base64
from dataclasses import dataclass
import time
from uuid import uuid4

from fastapi import HTTPException, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.models.translation_history import TranslationHistory
from app.models.voice_session import VoiceMessage, VoiceSession
from app.services.language_service import resolve_language
from app.services.speech_to_text_service import SttResult, transcribe_audio_bytes
from app.services.text_to_speech_service import TtsResult, synthesize_speech
from app.services.translation_service import TranslationResult, translate_text


@dataclass
class VoicePipelineResult:
    original_text: str
    translated_text: str
    source_language: str
    target_language: str
    detected_language: str | None
    audio_base64: str | None
    audio_mime_type: str | None
    voice_id: str | None
    stt_provider: str
    translation_provider: str
    tts_provider: str | None
    tts_error: str | None
    cache_hit: bool
    stt_latency_ms: float
    translation_latency_ms: float
    tts_latency_ms: float | None
    total_latency_ms: float
    status: str
    session_id: str | None
    history_id: int | None


def _persist_voice_records_sync(
    db: Session,
    *,
    user_id: int,
    session_id: str | None,
    speaker: str,
    source_language: str,
    target_language: str,
    detected_language: str | None,
    original_text: str,
    translated_text: str,
    provider: str,
    mode: str,
    status_label: str,
    stt_latency_ms: float | None,
    translation_latency_ms: float | None,
    tts_latency_ms: float | None,
    total_latency_ms: float | None,
    save_to_history: bool,
) -> tuple[str, int | None]:
    effective_session_id = session_id
    if not effective_session_id:
        effective_session_id = str(uuid4())
        session = VoiceSession(
            id=effective_session_id,
            user_id=user_id,
            mode=mode,
            title=f"{source_language} → {target_language}",
            speaker_a_language=source_language,
            speaker_b_language=target_language,
            status="ended" if mode == "normal" else "active",
        )
        db.add(session)
        db.flush()

    msg = VoiceMessage(
        session_id=effective_session_id,
        user_id=user_id,
        speaker=speaker,
        source_language=source_language,
        target_language=target_language,
        detected_language=detected_language,
        original_text=original_text,
        translated_text=translated_text,
        status=status_label,
        stt_latency_ms=stt_latency_ms,
        translation_latency_ms=translation_latency_ms,
        tts_latency_ms=tts_latency_ms,
        total_latency_ms=total_latency_ms,
    )
    db.add(msg)

    history_id: int | None = None
    if save_to_history and translated_text:
        hist = TranslationHistory(
            user_id=user_id,
            source_language=source_language,
            target_language=target_language,
            detected_language=detected_language,
            source_text=original_text,
            translated_text=translated_text,
            provider=provider,
            source_type="voice",
        )
        db.add(hist)
        db.flush()
        history_id = hist.id

    db.commit()
    return effective_session_id, history_id


async def process_voice_pipeline(
    *,
    raw_bytes: bytes,
    content_type: str | None,
    filename: str | None,
    source_language: str,
    target_language: str,
    voice: str | None,
    speaker: str = "User",
    mode: str = "normal",
    session_id: str | None = None,
    save_to_history: bool = True,
    user_id: int,
    db: Session,
) -> VoicePipelineResult:
    pipeline_started = time.perf_counter()

    # Validate target language upfront before spending STT cost
    target_resolved = resolve_language(target_language, allow_auto=False)
    resolve_language(source_language, allow_auto=True)

    # 1. Speech-to-Text
    stt: SttResult = await transcribe_audio_bytes(
        raw_bytes=raw_bytes,
        content_type=content_type,
        filename=filename,
        language=source_language,
    )

    if not stt.text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="No speech was recognized in the recording. Speak closer to the microphone and try again.",
        )

    # 2. Translation (reuse existing translation_service; preserve transcription on failure)
    tr_started = time.perf_counter()
    try:
        translation: TranslationResult = await translate_text(
            text=stt.text,
            source_language=stt.detected_language or stt.language,
            target_language=target_resolved.name,
        )
    except HTTPException as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "message": exc.detail if isinstance(exc.detail, str) else "Translation failed.",
                "original_text": stt.text,
                "source_language": stt.language,
                "detected_language": stt.detected_language,
                "stt_provider": stt.provider,
                "stt_latency_ms": stt.stt_latency_ms,
            },
        )
    tr_latency_ms = round((time.perf_counter() - tr_started) * 1000, 2)

    # 3. Text-to-Speech (graceful degradation if TTS fails so translation isn't lost)
    tts: TtsResult | None = None
    tts_error: str | None = None
    try:
        tts = await synthesize_speech(
            text=translation.translated_text,
            language=target_resolved.name,
            voice=voice,
        )
    except HTTPException as exc:
        tts_error = exc.detail if isinstance(exc.detail, str) else "Speech synthesis failed."

    total_latency_ms = round((time.perf_counter() - pipeline_started) * 1000, 2)
    status_label = "tts_failed" if tts_error else "completed"

    saved_session_id, history_id = await run_in_threadpool(
        _persist_voice_records_sync,
        db,
        user_id=user_id,
        session_id=session_id,
        speaker=speaker,
        source_language=translation.source_language,
        target_language=translation.target_language,
        detected_language=stt.detected_language or translation.detected_language,
        original_text=stt.text,
        translated_text=translation.translated_text,
        provider=translation.provider,
        mode=mode,
        status_label=status_label,
        stt_latency_ms=stt.stt_latency_ms,
        translation_latency_ms=tr_latency_ms,
        tts_latency_ms=tts.tts_latency_ms if tts else None,
        total_latency_ms=total_latency_ms,
        save_to_history=save_to_history,
    )

    audio_b64 = (
        base64.b64encode(tts.audio_bytes).decode("ascii") if tts else None
    )

    return VoicePipelineResult(
        original_text=stt.text,
        translated_text=translation.translated_text,
        source_language=translation.source_language,
        target_language=translation.target_language,
        detected_language=stt.detected_language or translation.detected_language,
        audio_base64=audio_b64,
        audio_mime_type=tts.mime_type if tts else None,
        voice_id=tts.voice_id if tts else None,
        stt_provider=stt.provider,
        translation_provider=translation.provider,
        tts_provider=tts.provider if tts else None,
        tts_error=tts_error,
        cache_hit=translation.cache_hit,
        stt_latency_ms=stt.stt_latency_ms,
        translation_latency_ms=tr_latency_ms,
        tts_latency_ms=tts.tts_latency_ms if tts else None,
        total_latency_ms=total_latency_ms,
        status=status_label,
        session_id=saved_session_id,
        history_id=history_id,
    )
