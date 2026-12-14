from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.user import UserResponse, UserUpdate
from app.services.language_service import resolve_language
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/api/user", tags=["User Profile"])


@router.get("/profile", response_model=UserResponse)
def get_profile(current_user: User = Depends(get_current_user)):
    return current_user


@router.patch("/profile", response_model=UserResponse)
def update_profile(
    payload: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()

    if payload.preferred_language is not None:
        current_user.preferred_language = resolve_language(
            payload.preferred_language, allow_auto=False
        ).name

    if payload.notifications_enabled is not None:
        current_user.notifications_enabled = payload.notifications_enabled

    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return current_user
