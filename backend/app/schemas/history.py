from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class HistoryCreate(BaseModel):
    source_language: str = Field(min_length=2, max_length=50)
    target_language: str = Field(min_length=2, max_length=50)
    detected_language: str | None = Field(default=None, max_length=50)
    source_text: str = Field(min_length=1, max_length=10000)
    translated_text: str = Field(min_length=1, max_length=10000)
    provider: str = Field(default="manual", max_length=64)
    source_type: str = Field(default="text", max_length=32)


class HistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_language: str
    target_language: str
    detected_language: str | None = None
    source_text: str
    translated_text: str
    provider: str
    source_type: str
    created_at: datetime


class HistoryListResponse(BaseModel):
    items: list[HistoryResponse]
    total: int
    limit: int = 50
    offset: int = 0
    has_more: bool = False


class MessageResponse(BaseModel):
    status: str = "success"
    message: str
    deleted_count: int | None = None
