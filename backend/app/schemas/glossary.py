from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class GlossaryCreate(BaseModel):
    term: str = Field(min_length=1, max_length=255)
    meaning: str = Field(min_length=1, max_length=500)
    language: str = Field(min_length=2, max_length=50)
    notes: str | None = Field(default=None, max_length=500)


class GlossaryUpdate(BaseModel):
    term: str | None = Field(default=None, min_length=1, max_length=255)
    meaning: str | None = Field(default=None, min_length=1, max_length=500)
    language: str | None = Field(default=None, min_length=2, max_length=50)
    notes: str | None = Field(default=None, max_length=500)


class GlossaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    term: str
    meaning: str
    language: str
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class GlossaryListResponse(BaseModel):
    items: list[GlossaryResponse]
    total: int
