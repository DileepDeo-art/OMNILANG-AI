import time

from fastapi import APIRouter, Depends, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.translation_history import TranslationHistory
from app.models.user import User
from app.schemas.translation import TranslationRequest, TranslationResponse
from app.services.translation_service import TranslationResult, translate_text
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/api/translate", tags=["Translation"])


def _persist_translation_history(
    db: Session,
    *,
    user_id: int,
    source_text: str,
    source_type: str,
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
        source_type=source_type,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry.id


@router.post("", response_model=TranslationResponse)
async def translate(
    payload: TranslationRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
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
            _persist_translation_history,
            db,
            user_id=current_user.id,
            source_text=clean_text,
            source_type=payload.source_type,
            result=result,
        )

    total_latency = round((time.perf_counter() - started) * 1000, 2)
    response.headers["X-Cache"] = "HIT" if result.cache_hit else "MISS"

    return TranslationResponse(
        source_text=clean_text,
        translated_text=result.translated_text,
        source_language=result.source_language,
        target_language=result.target_language,
        detected_language=result.detected_language,
        provider=result.provider,
        history_id=history_id,
        cache_hit=result.cache_hit,
        latency_ms=total_latency,
        provider_latency_ms=result.provider_latency_ms,
    )
