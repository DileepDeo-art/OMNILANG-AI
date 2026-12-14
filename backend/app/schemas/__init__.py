from app.schemas.auth import AuthResponse, LogoutResponse, UserLogin, UserRegister
from app.schemas.glossary import (
    GlossaryCreate,
    GlossaryListResponse,
    GlossaryResponse,
    GlossaryUpdate,
)
from app.schemas.history import (
    HistoryCreate,
    HistoryListResponse,
    HistoryResponse,
    MessageResponse,
)
from app.schemas.language import LanguageInfo, LanguagesResponse
from app.schemas.ocr import OcrExtractResponse, OcrTranslateResponse
from app.schemas.translation import TranslationRequest, TranslationResponse
from app.schemas.user import UserResponse, UserUpdate

__all__ = [
    "UserRegister",
    "UserLogin",
    "AuthResponse",
    "LogoutResponse",
    "UserResponse",
    "UserUpdate",
    "LanguageInfo",
    "LanguagesResponse",
    "TranslationRequest",
    "TranslationResponse",
    "HistoryCreate",
    "HistoryResponse",
    "HistoryListResponse",
    "MessageResponse",
    "GlossaryCreate",
    "GlossaryUpdate",
    "GlossaryResponse",
    "GlossaryListResponse",
    "OcrExtractResponse",
    "OcrTranslateResponse",
]
