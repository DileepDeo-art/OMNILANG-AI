from pydantic import BaseModel, Field


class TranslationRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10000)
    source_language: str = Field(default="auto", min_length=2, max_length=50)
    target_language: str = Field(min_length=2, max_length=50)
    source_type: str = Field(
        default="text", pattern="^(text|camera|image|document|voice)$"
    )
    save_to_history: bool = True


class TranslationResponse(BaseModel):
    source_text: str
    translated_text: str
    source_language: str
    target_language: str
    detected_language: str | None = None
    provider: str
    history_id: int | None = None
    cache_hit: bool = False
    latency_ms: float | None = None
    provider_latency_ms: float | None = None
