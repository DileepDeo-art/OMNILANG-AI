import time

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.translation_history import TranslationHistory
from app.models.user import User
from app.schemas.ocr import OcrExtractResponse, OcrTranslateResponse
from app.services.ocr_service import extract_text_from_upload
from app.services.translation_service import TranslationResult, translate_text
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/api/ocr", tags=["OCR & Camera"])


def _persist_ocr_history(
    db: Session,
    *,
    user_id: int,
    extracted_text: str,
    translation: TranslationResult,
) -> int:
    entry = TranslationHistory(
        user_id=user_id,
        source_language=translation.source_language,
        target_language=translation.target_language,
        detected_language=translation.detected_language,
        source_text=extracted_text,
        translated_text=translation.translated_text,
        provider=translation.provider,
        source_type="camera",
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry.id


@router.post("/extract", response_model=OcrExtractResponse)
async def extract_image_text(
    file: UploadFile = File(...),
    language: str = Form(default="English"),
    _current_user: User = Depends(get_current_user),
):
    ocr_result = await extract_text_from_upload(file, language=language)
    return OcrExtractResponse(
        extracted_text=ocr_result.extracted_text,
        language=ocr_result.language,
        ocr_provider=ocr_result.ocr_provider,
        confidence=ocr_result.confidence,
        image_width=ocr_result.image_width,
        image_height=ocr_result.image_height,
    )


@router.post("/translate", response_model=OcrTranslateResponse)
async def extract_and_translate_image(
    response: Response,
    file: UploadFile = File(...),
    source_language: str = Form(default="auto"),
    target_language: str = Form(default="Hindi"),
    save_to_history: bool = Form(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    started = time.perf_counter()
    ocr_result = await extract_text_from_upload(file, language=source_language)
    if not ocr_result.extracted_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="No readable text was detected in the uploaded image.",
        )

    translation = await translate_text(
        text=ocr_result.extracted_text,
        source_language=source_language,
        target_language=target_language,
    )

    history_id: int | None = None
    if save_to_history:
        history_id = await run_in_threadpool(
            _persist_ocr_history,
            db,
            user_id=current_user.id,
            extracted_text=ocr_result.extracted_text,
            translation=translation,
        )

    total_latency = round((time.perf_counter() - started) * 1000, 2)
    response.headers["X-Cache"] = "HIT" if translation.cache_hit else "MISS"

    return OcrTranslateResponse(
        extracted_text=ocr_result.extracted_text,
        language=ocr_result.language,
        ocr_provider=ocr_result.ocr_provider,
        confidence=ocr_result.confidence,
        image_width=ocr_result.image_width,
        image_height=ocr_result.image_height,
        translated_text=translation.translated_text,
        source_language=translation.source_language,
        target_language=translation.target_language,
        detected_language=translation.detected_language,
        translation_provider=translation.provider,
        history_id=history_id,
        cache_hit=translation.cache_hit,
        latency_ms=total_latency,
    )
