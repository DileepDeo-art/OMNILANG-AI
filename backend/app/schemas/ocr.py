from pydantic import BaseModel


class OcrExtractResponse(BaseModel):
    extracted_text: str
    language: str
    ocr_provider: str
    confidence: float | None = None
    image_width: int
    image_height: int


class OcrTranslateResponse(OcrExtractResponse):
    translated_text: str
    source_language: str
    target_language: str
    detected_language: str | None = None
    translation_provider: str
    history_id: int | None = None
    cache_hit: bool = False
    latency_ms: float | None = None
