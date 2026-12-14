from pydantic import BaseModel


class LanguageInfo(BaseModel):
    code: str
    name: str
    native_name: str
    ocr_code: str | None = None
    rtl: bool = False
    is_auto_detect: bool = False


class LanguagesResponse(BaseModel):
    languages: list[LanguageInfo]
    supports_auto_detect: bool = True
    provider: str
