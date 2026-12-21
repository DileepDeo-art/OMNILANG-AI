from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import time

from fastapi import HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models.translation_history import TranslationHistory
from app.services.language_service import resolve_language
from app.services.translation_service import TranslationResult, translate_text

ALLOWED_DOCUMENT_EXTENSIONS = {".pdf", ".docx", ".txt"}


@dataclass
class DocumentExtractResult:
    filename: str
    file_type: str
    extracted_text: str
    paragraphs: list[str]
    page_count: int | None
    character_count: int


def _safe_filename(raw_name: str | None) -> str:
    base = Path(raw_name or "document.txt").name
    return base or "document.txt"


def _extract_txt_sync(raw_bytes: bytes) -> tuple[str, int]:
    for encoding in ("utf-8-sig", "utf-8", "utf-16", "latin-1"):
        try:
            text = raw_bytes.decode(encoding)
            return text.replace("\r\n", "\n").replace("\r", "\n"), 1
        except UnicodeDecodeError:
            continue
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Could not decode text file encoding.",
    )


def _extract_docx_sync(raw_bytes: bytes) -> tuple[str, int]:
    try:
        from docx import Document

        doc = Document(BytesIO(raw_bytes))
        blocks: list[str] = []
        for para in doc.paragraphs:
            cleaned = (para.text or "").strip()
            if cleaned:
                blocks.append(cleaned)
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                if cells:
                    blocks.append(" | ".join(cells))
        return "\n\n".join(blocks), 1
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded DOCX file is invalid or corrupted.",
        ) from exc


def _extract_pdf_sync(raw_bytes: bytes) -> tuple[str, int]:
    try:
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(raw_bytes))
        if reader.is_encrypted:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Uploaded PDF is password-protected or encrypted. Decrypt it before uploading.",
            )
        pages_text: list[str] = []
        for page in reader.pages:
            raw_page = (page.extract_text() or "").replace("\r\n", "\n").strip()
            if raw_page:
                pages_text.append(raw_page)
        return "\n\n".join(pages_text), len(reader.pages)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded PDF file could not be parsed.",
        ) from exc


def _split_paragraphs(text: str) -> list[str]:
    blocks = [b.strip() for b in text.split("\n\n") if b.strip()]
    if blocks:
        return blocks
    return [line.strip() for line in text.splitlines() if line.strip()]


async def extract_document_upload(
    file: UploadFile,
    *,
    settings: Settings | None = None,
) -> DocumentExtractResult:
    cfg = settings or get_settings()
    filename = _safe_filename(file.filename)
    ext = Path(filename).suffix.lower()

    if ext not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"Unsupported document format '{ext or 'unknown'}'. "
                "Supported formats: .pdf, .docx, .txt"
            ),
        )

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded document file is empty.",
        )

    if len(raw_bytes) > cfg.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Document exceeds maximum allowed size of {cfg.MAX_UPLOAD_SIZE_MB} MB.",
        )

    if ext == ".txt":
        extracted, page_count = await run_in_threadpool(_extract_txt_sync, raw_bytes)
    elif ext == ".docx":
        extracted, page_count = await run_in_threadpool(_extract_docx_sync, raw_bytes)
    else:
        extracted, page_count = await run_in_threadpool(_extract_pdf_sync, raw_bytes)

    cleaned = extracted.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="No extractable text was found in this document.",
        )

    paragraphs = _split_paragraphs(cleaned)
    return DocumentExtractResult(
        filename=filename,
        file_type=ext.lstrip("."),
        extracted_text=cleaned,
        paragraphs=paragraphs,
        page_count=page_count,
        character_count=len(cleaned),
    )


def _persist_document_history_sync(
    db: Session,
    *,
    user_id: int,
    source_text: str,
    translated_text: str,
    source_language: str,
    target_language: str,
    detected_language: str | None,
    provider: str,
) -> int:
    entry = TranslationHistory(
        user_id=user_id,
        source_language=source_language,
        target_language=target_language,
        detected_language=detected_language,
        source_text=source_text,
        translated_text=translated_text,
        provider=provider,
        source_type="document",
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry.id


async def extract_and_translate_document(
    *,
    file: UploadFile,
    source_language: str,
    target_language: str,
    save_to_history: bool,
    user_id: int,
    db: Session,
    settings: Settings | None = None,
) -> dict:
    cfg = settings or get_settings()
    resolve_language(source_language, allow_auto=True)
    resolve_language(target_language, allow_auto=False)

    started = time.perf_counter()
    extracted = await extract_document_upload(file, settings=cfg)

    # Batch paragraphs up to safe per-call limit while preserving paragraph boundaries without truncation
    batches: list[list[str]] = []
    current_batch: list[str] = []
    current_len = 0
    max_batch_chars = min(4000, max(500, cfg.MAX_TRANSLATION_CHARS // 2))

    for para in extracted.paragraphs:
        if len(para) > cfg.MAX_TRANSLATION_CHARS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"A paragraph exceeds the maximum translatable block size "
                    f"of {cfg.MAX_TRANSLATION_CHARS} characters."
                ),
            )
        if current_len + len(para) + 2 > max_batch_chars and current_batch:
            batches.append(current_batch)
            current_batch = [para]
            current_len = len(para)
        else:
            current_batch.append(para)
            current_len += len(para) + 2

    if current_batch:
        batches.append(current_batch)

    translated_parts: list[str] = []
    last_result: TranslationResult | None = None
    all_cache_hits = True

    for batch in batches:
        joined_batch = "\n\n".join(batch)
        res = await translate_text(
            text=joined_batch,
            source_language=source_language,
            target_language=target_language,
            settings=cfg,
        )
        translated_parts.append(res.translated_text)
        last_result = res
        if not res.cache_hit:
            all_cache_hits = False

    full_translation = "\n\n".join(translated_parts).strip()
    source_lang_name = last_result.source_language if last_result else source_language
    target_lang_name = last_result.target_language if last_result else target_language
    detected_lang = last_result.detected_language if last_result else None
    provider_name = last_result.provider if last_result else cfg.TRANSLATION_PROVIDER

    history_id: int | None = None
    if save_to_history and full_translation:
        history_id = await run_in_threadpool(
            _persist_document_history_sync,
            db,
            user_id=user_id,
            source_text=extracted.extracted_text,
            translated_text=full_translation,
            source_language=source_lang_name,
            target_language=target_lang_name,
            detected_language=detected_lang,
            provider=provider_name,
        )

    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    return {
        "filename": extracted.filename,
        "file_type": extracted.file_type,
        "page_count": extracted.page_count,
        "paragraph_count": len(extracted.paragraphs),
        "character_count": extracted.character_count,
        "extracted_text": extracted.extracted_text,
        "translated_text": full_translation,
        "source_language": source_lang_name,
        "target_language": target_lang_name,
        "detected_language": detected_lang,
        "provider": provider_name,
        "history_id": history_id,
        "cache_hit": all_cache_hits,
        "latency_ms": latency_ms,
    }
