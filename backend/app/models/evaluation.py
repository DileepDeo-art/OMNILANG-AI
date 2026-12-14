from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.database import Base


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"

    id = Column(
        String(36), primary_key=True, index=True, default=lambda: str(uuid4())
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    suite_type = Column(String(40), nullable=False, index=True)
    provider = Column(String(60), nullable=False)
    model_version = Column(String(80), nullable=False, default="v1")
    status = Column(String(30), nullable=False, default="completed")
    config_json = Column(Text, nullable=False, default="{}")
    summary_json = Column(Text, nullable=False, default="{}")
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    results = relationship(
        "EvaluationResult",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="EvaluationResult.id",
    )

    __table_args__ = (
        Index("ix_eval_runs_user_suite_created", "user_id", "suite_type", "created_at"),
    )


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(
        String(36),
        ForeignKey("evaluation_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    suite_type = Column(String(40), nullable=False, index=True)
    category = Column(String(60), nullable=False, default="general")
    text_length_bucket = Column(String(20), nullable=True)

    source_language = Column(String(50), nullable=True)
    target_language = Column(String(50), nullable=True)
    expected_language = Column(String(50), nullable=True)
    detected_language = Column(String(50), nullable=True)

    input_text = Column(Text, nullable=True)
    reference_text = Column(Text, nullable=True)
    predicted_text = Column(Text, nullable=True)

    bleu_score = Column(Float, nullable=True)
    chrf_score = Column(Float, nullable=True)
    ter_score = Column(Float, nullable=True)
    semantic_similarity = Column(Float, nullable=True)
    comet_score = Column(Float, nullable=True)
    wer_score = Column(Float, nullable=True)
    cer_score = Column(Float, nullable=True)

    is_correct = Column(Boolean, nullable=True)
    confidence_score = Column(Float, nullable=True)

    audio_format_valid = Column(Boolean, nullable=True)
    audio_bytes_count = Column(Integer, nullable=True)
    voice_id = Column(String(120), nullable=True)

    latency_ms = Column(Float, nullable=True)
    provider_latency_ms = Column(Float, nullable=True)
    cache_hit = Column(Boolean, nullable=False, default=False)

    provider = Column(String(60), nullable=True)
    model_version = Column(String(80), nullable=True)
    status = Column(String(30), nullable=False, default="passed", index=True)
    error_message = Column(Text, nullable=True)
    metadata_json = Column(Text, nullable=False, default="{}")
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    run = relationship("EvaluationRun", back_populates="results")

    __table_args__ = (
        Index("ix_eval_results_user_suite", "user_id", "suite_type", "created_at"),
    )
