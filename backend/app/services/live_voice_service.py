import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import time

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.models.voice_session import VoiceSession
from app.services.voice_translation_service import process_voice_pipeline


class LiveSessionCoordinator:
    """
    Coordinates per-session chunk ordering, duplicate audio chunk avoidance,
    pause/resume state, and non-overlapping processing for a live conversation.
    """

    def __init__(self, session_id: str, user_id: int) -> None:
        self.session_id = session_id
        self.user_id = user_id
        self.lock = asyncio.Lock()
        self.paused = False
        self.last_seq = -1
        self.recent_hashes: set[str] = set()

    def is_duplicate_or_stale(self, seq: int | None, raw_bytes: bytes) -> str | None:
        if seq is not None and seq <= self.last_seq:
            return f"Duplicate or out-of-order audio chunk seq={seq} skipped."

        digest = hashlib.sha256(raw_bytes).hexdigest()
        if digest in self.recent_hashes:
            return "Duplicate audio chunk skipped."

        if len(self.recent_hashes) > 32:
            self.recent_hashes.clear()
        self.recent_hashes.add(digest)
        if seq is not None:
            self.last_seq = seq
        return None


def _get_owned_session_sync(
    db: Session, session_id: str, user_id: int
) -> VoiceSession | None:
    return (
        db.query(VoiceSession)
        .filter(
            VoiceSession.id == session_id,
            VoiceSession.user_id == user_id,
        )
        .first()
    )


def _update_session_status_sync(
    db: Session,
    *,
    session_id: str,
    user_id: int,
    status_value: str,
    duration_seconds: int | None = None,
) -> None:
    session = _get_owned_session_sync(db, session_id, user_id)
    if not session:
        return
    session.status = status_value
    if duration_seconds is not None:
        session.duration_seconds = max(0, duration_seconds)
    if status_value == "ended":
        session.ended_at = datetime.now(timezone.utc)
    db.add(session)
    db.commit()


async def process_live_audio_chunk(
    *,
    coordinator: LiveSessionCoordinator,
    db: Session,
    payload: dict,
) -> dict:
    if coordinator.paused:
        return {
            "type": "chunk_skipped",
            "reason": "Session is currently paused.",
            "seq": payload.get("seq"),
        }

    audio_b64 = payload.get("audio_base64") or ""
    if not audio_b64:
        return {
            "type": "error",
            "seq": payload.get("seq"),
            "detail": "Empty audio chunk received.",
        }

    try:
        raw_bytes = base64.b64decode(audio_b64, validate=True)
    except Exception:
        return {
            "type": "error",
            "seq": payload.get("seq"),
            "detail": "Invalid base64 audio payload.",
        }

    seq = payload.get("seq")
    skip_reason = coordinator.is_duplicate_or_stale(seq, raw_bytes)
    if skip_reason:
        return {
            "type": "chunk_skipped",
            "seq": seq,
            "reason": skip_reason,
        }

    speaker = payload.get("speaker") or "Speaker A"
    source_language = payload.get("source_language") or "English"
    target_language = payload.get("target_language") or "Hindi"
    voice = payload.get("voice")
    mime_type = payload.get("mime_type") or "audio/webm"
    save_to_history = bool(payload.get("save_to_history", True))

    started = time.perf_counter()
    try:
        async with coordinator.lock:
            result = await process_voice_pipeline(
                raw_bytes=raw_bytes,
                content_type=mime_type,
                filename=f"chunk_{seq if seq is not None else 'live'}.webm",
                source_language=source_language,
                target_language=target_language,
                voice=voice,
                speaker=speaker,
                mode="live",
                session_id=coordinator.session_id,
                save_to_history=save_to_history,
                user_id=coordinator.user_id,
                db=db,
            )
    except HTTPException as exc:
        detail = exc.detail
        if isinstance(detail, dict):
            return {
                "type": "error",
                "seq": seq,
                "speaker": speaker,
                "status_code": exc.status_code,
                "detail": detail.get("message") or "Voice processing failed.",
                "original_text": detail.get("original_text"),
                "detected_language": detail.get("detected_language"),
                "stt_latency_ms": detail.get("stt_latency_ms"),
            }
        return {
            "type": "error",
            "seq": seq,
            "speaker": speaker,
            "status_code": exc.status_code,
            "detail": str(detail),
        }

    chunk_latency_ms = round((time.perf_counter() - started) * 1000, 2)
    return {
        "type": "transcript_result",
        "seq": seq,
        "pipeline_mode": "near_real_time_chunked",
        "session_id": result.session_id,
        "speaker": speaker,
        "source_language": result.source_language,
        "target_language": result.target_language,
        "detected_language": result.detected_language,
        "original_text": result.original_text,
        "translated_text": result.translated_text,
        "audio_base64": result.audio_base64,
        "audio_mime_type": result.audio_mime_type,
        "voice_id": result.voice_id,
        "stt_provider": result.stt_provider,
        "translation_provider": result.translation_provider,
        "tts_provider": result.tts_provider,
        "tts_error": result.tts_error,
        "cache_hit": result.cache_hit,
        "stt_latency_ms": result.stt_latency_ms,
        "translation_latency_ms": result.translation_latency_ms,
        "tts_latency_ms": result.tts_latency_ms,
        "total_latency_ms": chunk_latency_ms,
    }


async def set_session_status(
    db: Session,
    *,
    session_id: str,
    user_id: int,
    status_value: str,
    duration_seconds: int | None = None,
) -> None:
    await run_in_threadpool(
        _update_session_status_sync,
        db,
        session_id=session_id,
        user_id=user_id,
        status_value=status_value,
        duration_seconds=duration_seconds,
    )
