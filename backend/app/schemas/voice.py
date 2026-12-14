from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class VoiceInfo(BaseModel):
    id: str
    name: str
    gender: str
    language: str
    language_code: str
    provider: str


class SttDiagnosticsResponse(BaseModel):
    stt_provider: str
    stt_model: str
    api_key_configured: bool
    api_key_source: str
    local_server_configured: bool
    provider_initialized: bool
    env_file: str
    env_file_exists: bool
    detail: str


class VoicesCatalogResponse(BaseModel):
    stt_provider: str
    stt_configured: bool
    tts_provider: str
    tts_configured: bool
    max_audio_upload_mb: int
    max_recording_duration_seconds: int
    voices: list[VoiceInfo]


class VoiceTranscribeResponse(BaseModel):
    text: str
    language: str
    detected_language: str | None = None
    stt_provider: str
    duration_seconds: float | None = None
    stt_latency_ms: float
    status: str = "completed"


class VoiceTranslateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10000)
    source_language: str = Field(default="auto", min_length=2, max_length=50)
    target_language: str = Field(min_length=2, max_length=50)
    save_to_history: bool = True


class VoiceTranslateResponse(BaseModel):
    source_text: str
    translated_text: str
    source_language: str
    target_language: str
    detected_language: str | None = None
    provider: str
    cache_hit: bool = False
    translation_latency_ms: float
    history_id: int | None = None


class VoiceSpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4096)
    language: str = Field(default="English", min_length=2, max_length=50)
    voice: str | None = Field(default=None, max_length=120)
    response_format: str = Field(default="audio", pattern="^(audio|json)$")


class VoiceSpeakJsonResponse(BaseModel):
    audio_base64: str
    mime_type: str
    voice_id: str
    language: str
    tts_provider: str
    tts_latency_ms: float


class VoiceProcessResponse(BaseModel):
    original_text: str
    translated_text: str
    source_language: str
    target_language: str
    detected_language: str | None = None
    audio_base64: str | None = None
    audio_mime_type: str | None = None
    voice_id: str | None = None
    stt_provider: str
    translation_provider: str
    tts_provider: str | None = None
    tts_error: str | None = None
    cache_hit: bool = False
    stt_latency_ms: float
    translation_latency_ms: float
    tts_latency_ms: float | None = None
    total_latency_ms: float
    status: str = "completed"
    session_id: str | None = None
    history_id: int | None = None


class VoiceSessionCreate(BaseModel):
    mode: str = Field(default="live", pattern="^(normal|live)$")
    title: str | None = Field(default=None, max_length=160)
    speaker_a_language: str = Field(default="English", min_length=2, max_length=50)
    speaker_b_language: str = Field(default="Hindi", min_length=2, max_length=50)


class VoiceSessionUpdate(BaseModel):
    status: str | None = Field(default=None, pattern="^(active|paused|ended)$")
    speaker_a_language: str | None = Field(default=None, min_length=2, max_length=50)
    speaker_b_language: str | None = Field(default=None, min_length=2, max_length=50)
    duration_seconds: int | None = Field(default=None, ge=0, le=86400)


class VoiceMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: str
    speaker: str
    source_language: str
    target_language: str
    detected_language: str | None = None
    original_text: str
    translated_text: str
    status: str
    stt_latency_ms: float | None = None
    translation_latency_ms: float | None = None
    tts_latency_ms: float | None = None
    total_latency_ms: float | None = None
    created_at: datetime


class VoiceSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    mode: str
    title: str
    speaker_a_language: str
    speaker_b_language: str
    status: str
    duration_seconds: int
    created_at: datetime
    updated_at: datetime
    ended_at: datetime | None = None
    message_count: int = 0


class VoiceSessionDetailResponse(VoiceSessionResponse):
    messages: list[VoiceMessageResponse] = []


class VoiceSessionListResponse(BaseModel):
    items: list[VoiceSessionResponse]
    total: int
