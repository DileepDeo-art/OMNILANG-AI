from fastapi import APIRouter, Query

from app.config import get_settings
from app.schemas.language import LanguageInfo, LanguagesResponse
from app.services.language_service import list_languages

router = APIRouter(prefix="/api/languages", tags=["Languages"])


@router.get("", response_model=LanguagesResponse)
async def get_supported_languages(
    include_auto: bool = Query(default=True),
):
    settings = get_settings()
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
    return LanguagesResponse(
        languages=items,
        supports_auto_detect=True,
        provider=settings.TRANSLATION_PROVIDER,
    )
