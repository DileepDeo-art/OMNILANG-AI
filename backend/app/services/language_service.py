from dataclasses import dataclass
from fastapi import HTTPException, status
from langdetect import DetectorFactory, LangDetectException, detect_langs

DetectorFactory.seed = 0

_MIN_RELIABLE_LATIN_CHARS = 8
_MIN_LANGDETECT_CONFIDENCE = 0.75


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

_LANGDETECT_ALIASES: dict[str, str] = {
    "zh-cn": "zh",
    "zh-tw": "zh",
    "zh-hans": "zh",
    "zh-hant": "zh",
    "pt-br": "pt",
    "pt-pt": "pt",
    "en-us": "en",
    "en-gb": "en",
    "es-es": "es",
    "fr-fr": "fr",
    "de-de": "de",
    "ja-jp": "ja",
    "ko-kr": "ko",
    "ar-sa": "ar",
    "it-it": "it",
    "ru-ru": "ru",
    "hi-in": "hi",
}

_ROMAN_HINDI_HINTS = {
    "aap",
    "kya",
    "hai",
    "hain",
    "nahi",
    "nahin",
    "mein",
    "hum",
    "tum",
    "mera",
    "meri",
    "kal",
    "subah",
    "karoge",
    "kaise",
    "hoon",
    "theek",
    "acha",
    "bhai",
}


def resolve_language(
    value: str, *, allow_auto: bool = False
) -> SupportedLanguage:
    normalized = (value or "").strip().lower()
    mapped = _LANGDETECT_ALIASES.get(normalized, normalized)
    lang = _BY_KEY.get(mapped)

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


def detect_language_with_meta(
    text: str,
) -> tuple[SupportedLanguage, float | None, str, bool]:
    """
    Deterministic multilingual language detection.
    Returns (language, confidence, method, is_reliable):
    1. Counts Unicode script blocks across the entire text to pick the dominant script,
       disambiguating Japanese Kana+Kanji from Chinese Han accurately.
    2. Runs seeded `langdetect` for Latin-script languages (`en`, `fr`, `de`, `es`,
       `pt`, `it`) only when sufficient alphabetic characters and confidence exist.
    3. Flags short, ambiguous, or Romanized-Hindi inputs with `is_reliable=False`
       rather than claiming false certainty.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return _BY_KEY["en"], None, "empty_fallback", False

    counts = {
        "hi": 0,
        "ja_kana": 0,
        "zh_han": 0,
        "ko": 0,
        "ar": 0,
        "ru": 0,
        "latin": 0,
    }

    for ch in cleaned:
        code = ord(ch)
        if 0x0900 <= code <= 0x097F:
            counts["hi"] += 1
        elif 0x3040 <= code <= 0x30FF or 0x31F0 <= code <= 0x31FF:
            counts["ja_kana"] += 1
        elif 0x4E00 <= code <= 0x9FFF:
            counts["zh_han"] += 1
        elif 0xAC00 <= code <= 0xD7AF:
            counts["ko"] += 1
        elif 0x0600 <= code <= 0x06FF:
            counts["ar"] += 1
        elif 0x0400 <= code <= 0x04FF:
            counts["ru"] += 1
        elif ("a" <= ch <= "z") or ("A" <= ch <= "Z") or (0x00C0 <= code <= 0x024F):
            counts["latin"] += 1

    # Japanese combines Kana + Kanji (Han); sum both when Kana is present
    ja_total = counts["ja_kana"] + counts["zh_han"] if counts["ja_kana"] > 0 else 0
    non_latin_totals = {
        "hi": counts["hi"],
        "ja": ja_total,
        "zh": 0 if counts["ja_kana"] > 0 else counts["zh_han"],
        "ko": counts["ko"],
        "ar": counts["ar"],
        "ru": counts["ru"],
    }

    best_script_code, best_script_count = max(
        non_latin_totals.items(), key=lambda kv: kv[1]
    )
    total_non_latin = sum(non_latin_totals.values())
    total_alpha = total_non_latin + counts["latin"]

    if best_script_count > 0:
        ratio = round(best_script_count / max(1, total_alpha), 4)
        # Mixed-language text with dominant non-Latin script or minimal Latin tokens
        if best_script_count >= counts["latin"] or best_script_count >= 2:
            return _BY_KEY[best_script_code], ratio, "unicode_script", True

    if counts["latin"] < _MIN_RELIABLE_LATIN_CHARS:
        return _BY_KEY["en"], None, "short_latin_uncertain", False

    # Flag Romanized Hindi limitation honestly (langdetect lacks hi-Latn)
    words = {w.strip(".,!?;:\"'()[]{}").lower() for w in cleaned.split()}
    roman_hi_hits = len(words & _ROMAN_HINDI_HINTS)

    try:
        candidates = detect_langs(cleaned)
        if not candidates:
            return _BY_KEY["en"], None, "empty_candidates_fallback", False

        top = candidates[0]
        top_code = _LANGDETECT_ALIASES.get(top.lang.lower(), top.lang.lower())
        top_prob = round(float(top.prob), 4)

        if (
            top_code in _BY_KEY
            and not _BY_KEY[top_code].is_auto_detect
            and top_prob >= _MIN_LANGDETECT_CONFIDENCE
            and roman_hi_hits < 2
        ):
            return _BY_KEY[top_code], top_prob, "langdetect", True

        if roman_hi_hits >= 2:
            return _BY_KEY["en"], top_prob, "roman_hindi_unsupported", False

        for cand in candidates:
            mapped = _LANGDETECT_ALIASES.get(cand.lang.lower(), cand.lang.lower())
            if mapped in _BY_KEY and not _BY_KEY[mapped].is_auto_detect:
                prob = round(float(cand.prob), 4)
                return _BY_KEY[mapped], prob, "langdetect_low_confidence", False

        return _BY_KEY["en"], top_prob, "unsupported_script_fallback", False
    except (LangDetectException, Exception):
        return _BY_KEY["en"], None, "langdetect_error_fallback", False


def detect_script_language(text: str) -> SupportedLanguage:
    lang, _conf, _method, _reliable = detect_language_with_meta(text)
    return lang
