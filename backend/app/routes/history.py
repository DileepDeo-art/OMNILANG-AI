from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.translation_history import TranslationHistory
from app.models.user import User
from app.schemas.history import (
    HistoryCreate,
    HistoryListResponse,
    HistoryResponse,
    MessageResponse,
)
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/api/history", tags=["Translation History"])


@router.get("", response_model=HistoryListResponse)
def list_history(
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    filters = [TranslationHistory.user_id == current_user.id]

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                TranslationHistory.source_text.ilike(pattern),
                TranslationHistory.translated_text.ilike(pattern),
                TranslationHistory.source_language.ilike(pattern),
                TranslationHistory.target_language.ilike(pattern),
            )
        )

    total = (
        db.query(func.count(TranslationHistory.id))
        .filter(*filters)
        .scalar()
        or 0
    )

    rows = (
        db.query(TranslationHistory)
        .filter(*filters)
        .order_by(
            TranslationHistory.created_at.desc(),
            TranslationHistory.id.desc(),
        )
        .offset(offset)
        .limit(limit + 1)
        .all()
    )

    has_more = len(rows) > limit
    items = rows[:limit]

    return HistoryListResponse(
        items=[HistoryResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
        has_more=has_more,
    )


@router.post("", response_model=HistoryResponse, status_code=status.HTTP_201_CREATED)
def create_history_entry(
    payload: HistoryCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entry = TranslationHistory(
        user_id=current_user.id,
        source_language=payload.source_language.strip(),
        target_language=payload.target_language.strip(),
        detected_language=payload.detected_language,
        source_text=payload.source_text.strip(),
        translated_text=payload.translated_text.strip(),
        provider=payload.provider.strip(),
        source_type=payload.source_type.strip(),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/{history_id}", response_model=MessageResponse)
def delete_history_entry(
    history_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entry = (
        db.query(TranslationHistory)
        .filter(
            TranslationHistory.id == history_id,
            TranslationHistory.user_id == current_user.id,
        )
        .first()
    )
    if not entry:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="History entry not found.",
        )

    db.delete(entry)
    db.commit()
    return MessageResponse(message="History entry deleted.", deleted_count=1)


@router.delete("", response_model=MessageResponse)
def clear_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    deleted = (
        db.query(TranslationHistory)
        .filter(TranslationHistory.user_id == current_user.id)
        .delete(synchronize_session=False)
    )
    db.commit()
    return MessageResponse(
        message="Translation history cleared.",
        deleted_count=deleted,
    )
