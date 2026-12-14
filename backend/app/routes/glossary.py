from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.glossary import GlossaryEntry
from app.models.user import User
from app.schemas.glossary import (
    GlossaryCreate,
    GlossaryListResponse,
    GlossaryResponse,
    GlossaryUpdate,
)
from app.schemas.history import MessageResponse
from app.services.language_service import resolve_language
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/api/glossary", tags=["Glossary"])


@router.get("", response_model=GlossaryListResponse)
def list_glossary(
    search: str | None = Query(default=None, max_length=200),
    language: str | None = Query(default=None, max_length=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(GlossaryEntry).filter(
        GlossaryEntry.user_id == current_user.id
    )

    if language and language.strip():
        resolved = resolve_language(language, allow_auto=False).name
        query = query.filter(GlossaryEntry.language == resolved)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                GlossaryEntry.term.ilike(pattern),
                GlossaryEntry.meaning.ilike(pattern),
            )
        )

    items = query.order_by(GlossaryEntry.updated_at.desc(), GlossaryEntry.id.desc()).all()
    return GlossaryListResponse(
        items=[GlossaryResponse.model_validate(item) for item in items],
        total=len(items),
    )


@router.post("", response_model=GlossaryResponse, status_code=status.HTTP_201_CREATED)
def create_glossary_entry(
    payload: GlossaryCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lang_name = resolve_language(payload.language, allow_auto=False).name
    entry = GlossaryEntry(
        user_id=current_user.id,
        term=payload.term.strip(),
        meaning=payload.meaning.strip(),
        language=lang_name,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.patch("/{entry_id}", response_model=GlossaryResponse)
def update_glossary_entry(
    entry_id: int,
    payload: GlossaryUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entry = (
        db.query(GlossaryEntry)
        .filter(
            GlossaryEntry.id == entry_id,
            GlossaryEntry.user_id == current_user.id,
        )
        .first()
    )
    if not entry:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Glossary entry not found.",
        )

    if payload.term is not None:
        entry.term = payload.term.strip()
    if payload.meaning is not None:
        entry.meaning = payload.meaning.strip()
    if payload.language is not None:
        entry.language = resolve_language(payload.language, allow_auto=False).name
    if payload.notes is not None:
        entry.notes = payload.notes.strip() or None

    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/{entry_id}", response_model=MessageResponse)
def delete_glossary_entry(
    entry_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entry = (
        db.query(GlossaryEntry)
        .filter(
            GlossaryEntry.id == entry_id,
            GlossaryEntry.user_id == current_user.id,
        )
        .first()
    )
    if not entry:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Glossary entry not found.",
        )

    db.delete(entry)
    db.commit()
    return MessageResponse(message="Glossary entry deleted.", deleted_count=1)
