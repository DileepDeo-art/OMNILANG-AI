from fastapi import APIRouter, Query

from app.config import get_settings
from app.schemas.language import (
    LanguageInfo,
    LanguagesResponse,
    TranslationRouteInfo,
)
from app.services.language_service import list_languages
from app.services.model_manager import model_manager

router = APIRouter(prefix="/api/languages", tags=["Languages"])


@router.get("", response_model=LanguagesResponse)
async def get_supported_languages(
    include_auto: bool = Query(default=True),
):
    settings = get_settings()
    concrete_langs = list_languages(include_auto=False)
    allowed_codes = [lang.code for lang in concrete_langs]

    items = [
        LanguageInfo(
            code=lang.code,
            name=lang.name,
            native_name=lang.native_name,
            ocr_code=lang.ocr_code,
            rtl=lang.rtl,
            is_auto_detect=lang.is_auto_detect,
        )
        for lang in list_languages(include_auto=include_auto)
    ]

    installed = model_manager.get_installed_packages(settings)
    routes = model_manager.get_supported_routes(allowed_codes, settings)

    return LanguagesResponse(
        languages=items,
        supports_auto_detect=True,
        provider=settings.TRANSLATION_PROVIDER,
        installed_pairs=[f"{m.from_code}->{m.to_code}" for m in installed],
        available_routes=[TranslationRouteInfo(**r) for r in routes],
    )


@router.get("/models")
async def get_translation_models_status():
    settings = get_settings()
    allowed_codes = [lang.code for lang in list_languages(include_auto=False)]
    diag = model_manager.diagnostics(allowed_codes, settings)
    return {
        "provider": settings.TRANSLATION_PROVIDER,
        **diag,
    }
