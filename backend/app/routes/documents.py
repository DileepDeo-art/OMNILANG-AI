from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.services.document_service import (
    extract_and_translate_document,
    extract_document_upload,
)
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/api/documents", tags=["Documents"])


class DocumentExtractResponse(BaseModel):
    filename: str
    file_type: str
    page_count: int | None = None
    paragraph_count: int
    character_count: int
    extracted_text: str


class DocumentTranslateResponse(BaseModel):
    filename: str
    file_type: str
    page_count: int | None = None
    paragraph_count: int
    character_count: int
    extracted_text: str
    translated_text: str
    source_language: str
    target_language: str
    detected_language: str | None = None
    provider: str
    history_id: int | None = None
    cache_hit: bool = False
    latency_ms: float


@router.post("/extract", response_model=DocumentExtractResponse)
async def extract_document(
    file: UploadFile = File(...),
    _current_user: User = Depends(get_current_user),
):
    result = await extract_document_upload(file)
    return DocumentExtractResponse(
        filename=result.filename,
        file_type=result.file_type,
        page_count=result.page_count,
        paragraph_count=len(result.paragraphs),
        character_count=result.character_count,
        extracted_text=result.extracted_text,
    )


@router.post("/translate", response_model=DocumentTranslateResponse)
async def translate_document(
    response: Response,
    file: UploadFile = File(...),
    source_language: str = Form(default="auto"),
    target_language: str = Form(default="Hindi"),
    save_to_history: bool = Form(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = await extract_and_translate_document(
        file=file,
        source_language=source_language,
        target_language=target_language,
        save_to_history=save_to_history,
        user_id=current_user.id,
        db=db,
    )
    response.headers["X-Cache"] = "HIT" if data["cache_hit"] else "MISS"
    return DocumentTranslateResponse(**data)
