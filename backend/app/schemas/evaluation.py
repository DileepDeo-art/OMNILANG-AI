from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TranslationEvalRunRequest(BaseModel):
    language_pairs: list[str] | None = None
    length_buckets: list[str] | None = None
    categories: list[str] | None = None
    max_cases: int = Field(default=15, ge=1, le=30)
    concurrency: int = Field(default=2, ge=1, le=5)
    bypass_cache: bool = True
    measure_cache_hit: bool = False


class LanguageDetectionEvalRunRequest(BaseModel):
    categories: list[str] | None = None
    max_cases: int = Field(default=14, ge=1, le=30)
    include_code_switched: bool = True


class TtsEvalRunRequest(BaseModel):
    languages: list[str] | None = None
    max_cases: int = Field(default=6, ge=1, le=12)
    concurrency: int = Field(default=2, ge=1, le=4)


class EvaluationResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: str
    suite_type: str
    category: str
    text_length_bucket: str | None = None
    source_language: str | None = None
    target_language: str | None = None
    expected_language: str | None = None
    detected_language: str | None = None
    input_text: str | None = None
    reference_text: str | None = None
    predicted_text: str | None = None
    bleu_score: float | None = None
    chrf_score: float | None = None
    ter_score: float | None = None
    semantic_similarity: float | None = None
    comet_score: float | None = None
    wer_score: float | None = None
    cer_score: float | None = None
    is_correct: bool | None = None
    confidence_score: float | None = None
    audio_format_valid: bool | None = None
    audio_bytes_count: int | None = None
    voice_id: str | None = None
    latency_ms: float | None = None
    provider_latency_ms: float | None = None
    cache_hit: bool = False
    provider: str | None = None
    model_version: str | None = None
    status: str
    error_message: str | None = None
    metadata: dict[str, Any] = {}
    created_at: datetime


class EvaluationRunResponse(BaseModel):
    id: str
    suite_type: str
    provider: str
    model_version: str
    status: str
    config: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    created_at: datetime


class EvaluationRunExecutionResponse(BaseModel):
    run: EvaluationRunResponse
    results: list[EvaluationResultResponse]


class EvaluationResultsListResponse(BaseModel):
    items: list[EvaluationResultResponse]
    total: int
    limit: int
    offset: int


class EvaluationSummaryResponse(BaseModel):
    overview: dict[str, Any]
    translation_metrics: dict[str, Any]
    stt_metrics: dict[str, Any]
    language_detection_metrics: dict[str, Any]
    tts_metrics: dict[str, Any]
    latency_stats: dict[str, Any]
    language_pair_breakdown: list[dict[str, Any]]
    length_bucket_breakdown: list[dict[str, Any]]
    recent_runs: list[EvaluationRunResponse]
    readiness: dict[str, Any]
    unsupported_language_directions: list[dict[str, str]]
    human_evaluation_required: list[str]
    methodology_notes: list[str]
