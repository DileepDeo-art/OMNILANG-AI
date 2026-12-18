
from dataclasses import dataclass

from fastapi import HTTPException, status
from langdetect import DetectorFactory, detect, LangDetectException

DetectorFactory.seed = 0


@dataclass(frozen=True)
class SupportedLanguage:
    code: str
    name: str
    native_name: str
    ocr_code: str | None = None
    rtl: bool = False
    is_auto_detect: bool = False


SUPPORTED_LANGUAGES: list[SupportedLanguage] = [
    SupportedLanguage(
        code="auto",
        name="Auto Detect",
        native_name="Auto Detect",
        ocr_code="eng",
        is_auto_detect=True,
    ),
    SupportedLanguage(code="en", name="English", native_name="English", ocr_code="eng"),
    SupportedLanguage(code="hi", name="Hindi", native_name="हिन्दी", ocr_code="hin"),
    SupportedLanguage(code="es", name="Spanish", native_name="Español", ocr_code="spa"),
    SupportedLanguage(code="fr", name="French", native_name="Français", ocr_code="fra"),
    SupportedLanguage(code="de", name="German", native_name="Deutsch", ocr_code="deu"),
    SupportedLanguage(code="ja", name="Japanese", native_name="日本語", ocr_code="jpn"),
    SupportedLanguage(code="zh", name="Chinese", native_name="中文", ocr_code="chi_sim"),
    SupportedLanguage(
        code="ar", name="Arabic", native_name="العربية", ocr_code="ara", rtl=True
    ),
    SupportedLanguage(
        code="pt", name="Portuguese", native_name="Português", ocr_code="por"
    ),
    SupportedLanguage(code="ko", name="Korean", native_name="한국어", ocr_code="kor"),
    SupportedLanguage(code="it", name="Italian", native_name="Italiano", ocr_code="ita"),
    SupportedLanguage(code="ru", name="Russian", native_name="Русский", ocr_code="rus"),
]

_BY_KEY: dict[str, SupportedLanguage] = {}

for _lang in SUPPORTED_LANGUAGES:
    _BY_KEY[_lang.code.lower()] = _lang
    _BY_KEY[_lang.name.lower()] = _lang


def resolve_language(
    value: str, *, allow_auto: bool = False
) -> SupportedLanguage:
    normalized = (value or "").strip().lower()
    lang = _BY_KEY.get(normalized)

    if not lang:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported language: '{value}'. Call GET /api/languages for supported options.",
        )

    if lang.is_auto_detect and not allow_auto:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target language cannot be 'auto'. Select a concrete target language.",
        )

    return lang


def list_languages(*, include_auto: bool = True) -> list[SupportedLanguage]:
    if include_auto:
        return list(SUPPORTED_LANGUAGES)

    return [lang for lang in SUPPORTED_LANGUAGES if not lang.is_auto_detect]


def detect_script_language(text: str) -> SupportedLanguage:
    """
    Detect supported languages using Unicode scripts first,
    then langdetect for Latin-script languages.
    """

    text = (text or "").strip()

    if not text:
        return _BY_KEY["en"]

    for ch in text:
        code = ord(ch)

        if 0x0900 <= code <= 0x097F:
            return _BY_KEY["hi"]
        if 0x3040 <= code <= 0x30FF:
            return _BY_KEY["ja"]
        if 0x4E00 <= code <= 0x9FFF:
            return _BY_KEY["zh"]
        if 0xAC00 <= code <= 0xD7AF:
            return _BY_KEY["ko"]
        if 0x0600 <= code <= 0x06FF:
            return _BY_KEY["ar"]
        if 0x0400 <= code <= 0x04FF:
            return _BY_KEY["ru"]

    try:
        detected_code = detect(text)

        if detected_code in _BY_KEY:
            return _BY_KEY[detected_code]

    except LangDetectException:
        pass

    return _BY_KEY["en"]
