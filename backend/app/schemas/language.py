from pydantic import BaseModel


class LanguageInfo(BaseModel):
    code: str
    name: str
    native_name: str
    ocr_code: str | None = None
    rtl: bool = False
    is_auto_detect: bool = False


class TranslationRouteInfo(BaseModel):
    from_code: str
    to_code: str
    mode: str


class LanguagesResponse(BaseModel):
    languages: list[LanguageInfo]
    supports_auto_detect: bool = True
    provider: str
    installed_pairs: list[str] = []
    available_routes: list[TranslationRouteInfo] = []
