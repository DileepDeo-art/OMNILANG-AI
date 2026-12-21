from app.routes.auth import router as auth_router
from app.routes.documents import router as documents_router
from app.routes.evaluation import router as evaluation_router
from app.routes.glossary import router as glossary_router
from app.routes.health import router as health_router
from app.routes.history import router as history_router
from app.routes.languages import router as languages_router
from app.routes.ocr import router as ocr_router
from app.routes.translation import router as translation_router
from app.routes.user import router as user_router
from app.routes.voice import router as voice_router
from app.routes.voice_sessions import router as voice_sessions_router

__all__ = [
    "auth_router",
    "documents_router",
    "evaluation_router",
    "user_router",
    "languages_router",
    "translation_router",
    "history_router",
    "glossary_router",
    "ocr_router",
    "health_router",
    "voice_router",
    "voice_sessions_router",
]
