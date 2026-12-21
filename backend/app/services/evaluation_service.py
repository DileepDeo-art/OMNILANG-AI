import asyncio
import base64
import csv
import io
import json
import time
from typing import Any

from fastapi import HTTPException, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.data.evaluation_benchmarks import (
    LANGUAGE_DETECTION_BENCHMARK_CASES,
    STT_BENCHMARK_CONDITIONS,
    TRANSLATION_BENCHMARK_CASES,
    TTS_BENCHMARK_CASES,
    UNSUPPORTED_LANGUAGE_DIRECTIONS,
    TranslationBenchmarkCase,
)
from app.models.evaluation import EvaluationResult, EvaluationRun
from app.services.cache_service import cache_service
from app.services.evaluation_metrics import (
    compute_latency_stats,
    compute_stt_metrics,
    compute_translation_metrics,
    is_comet_available,
    is_valid_mp3_bytes,
)
from app.services.language_service import (
    detect_language_with_meta,
    list_languages,
    resolve_language,
)
from app.services.speech_to_text_service import (
    is_stt_configured,
    transcribe_audio_bytes,
)
from app.services.text_to_speech_service import is_tts_configured, synthesize_speech
from app.services.translation_service import PROVIDERS, translate_text


def _safe_json_loads(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def serialize_eval_result(row: EvaluationResult) -> dict[str, Any]:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "suite_type": row.suite_type,
        "category": row.category,
        "text_length_bucket": row.text_length_bucket,
        "source_language": row.source_language,
        "target_language": row.target_language,
        "expected_language": row.expected_language,
        "detected_language": row.detected_language,
        "input_text": row.input_text,
        "reference_text": row.reference_text,
        "predicted_text": row.predicted_text,
        "bleu_score": row.bleu_score,
        "chrf_score": row.chrf_score,
        "ter_score": row.ter_score,
        "semantic_similarity": row.semantic_similarity,
        "comet_score": row.comet_score,
        "wer_score": row.wer_score,
        "cer_score": row.cer_score,
        "is_correct": row.is_correct,
        "confidence_score": row.confidence_score,
        "audio_format_valid": row.audio_format_valid,
        "audio_bytes_count": row.audio_bytes_count,
        "voice_id": row.voice_id,
        "latency_ms": row.latency_ms,
        "provider_latency_ms": row.provider_latency_ms,
        "cache_hit": bool(row.cache_hit),
        "provider": row.provider,
        "model_version": row.model_version,
        "status": row.status,
        "error_message": row.error_message,
        "metadata": _safe_json_loads(row.metadata_json),
        "created_at": row.created_at,
    }


def serialize_eval_run(run: EvaluationRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "suite_type": run.suite_type,
        "provider": run.provider,
        "model_version": run.model_version,
        "status": run.status,
        "config": _safe_json_loads(run.config_json),
        "summary": _safe_json_loads(run.summary_json),
        "created_at": run.created_at,
    }


def _persist_run_and_results_sync(
    db: Session,
    *,
    user_id: int,
    suite_type: str,
    provider: str,
    model_version: str,
    run_status: str,
    config: dict[str, Any],
    summary: dict[str, Any],
    items: list[dict[str, Any]],
) -> tuple[EvaluationRun, list[EvaluationResult]]:
    run = EvaluationRun(
        user_id=user_id,
        suite_type=suite_type,
        provider=provider,
        model_version=model_version,
        status=run_status,
        config_json=json.dumps(config),
        summary_json=json.dumps(summary),
    )
    db.add(run)
    db.flush()

    rows: list[EvaluationResult] = []
    for item in items:
        row = EvaluationResult(
            run_id=run.id,
            user_id=user_id,
            suite_type=suite_type,
            category=item.get("category", "general"),
            text_length_bucket=item.get("text_length_bucket"),
            source_language=item.get("source_language"),
            target_language=item.get("target_language"),
            expected_language=item.get("expected_language"),
            detected_language=item.get("detected_language"),
            input_text=item.get("input_text"),
            reference_text=item.get("reference_text"),
            predicted_text=item.get("predicted_text"),
            bleu_score=item.get("bleu_score"),
            chrf_score=item.get("chrf_score"),
            ter_score=item.get("ter_score"),
            semantic_similarity=item.get("semantic_similarity"),
            comet_score=item.get("comet_score"),
            wer_score=item.get("wer_score"),
            cer_score=item.get("cer_score"),
            is_correct=item.get("is_correct"),
            confidence_score=item.get("confidence_score"),
            audio_format_valid=item.get("audio_format_valid"),
            audio_bytes_count=item.get("audio_bytes_count"),
            voice_id=item.get("voice_id"),
            latency_ms=item.get("latency_ms"),
            provider_latency_ms=item.get("provider_latency_ms"),
            cache_hit=bool(item.get("cache_hit", False)),
            provider=item.get("provider", provider),
            model_version=item.get("model_version", model_version),
            status=item.get("status", "passed"),
            error_message=item.get("error_message"),
            metadata_json=json.dumps(item.get("metadata") or {}),
        )
        db.add(row)
        rows.append(row)

    db.commit()
    db.refresh(run)
    for row in rows:
        db.refresh(row)
    return run, rows


def _translation_model_version(settings: Settings) -> tuple[str, str]:
    provider_key = (settings.TRANSLATION_PROVIDER or "argos").strip().lower()
    if provider_key == "openai":
        return provider_key, settings.OPENAI_MODEL or "gpt-4o-mini"
    if provider_key == "argos":
        return provider_key, "argos-v1"
    return provider_key, "v1"


def _select_translation_cases(
    *,
    language_pairs: list[str] | None,
    length_buckets: list[str] | None,
    categories: list[str] | None,
    max_cases: int,
) -> list[TranslationBenchmarkCase]:
    cases = list(TRANSLATION_BENCHMARK_CASES)
    if language_pairs:
        norm_pairs = {
            p.replace("→", "->").strip().lower() for p in language_pairs if p.strip()
        }
        cases = [
            c
            for c in cases
            if f"{c.source_language} -> {c.target_language}".lower() in norm_pairs
        ]
    if length_buckets:
        buckets = {b.strip().lower() for b in length_buckets if b.strip()}
        cases = [c for c in cases if c.length_bucket.lower() in buckets]
    if categories:
        cats = {cat.strip().lower() for cat in categories if cat.strip()}
        cases = [c for c in cases if c.category.lower() in cats]

    return cases[:max_cases]


async def run_translation_evaluation(
    *,
    db: Session,
    user_id: int,
    language_pairs: list[str] | None = None,
    length_buckets: list[str] | None = None,
    categories: list[str] | None = None,
    max_cases: int = 15,
    concurrency: int = 2,
    bypass_cache: bool = True,
    measure_cache_hit: bool = False,
    settings: Settings | None = None,
) -> tuple[EvaluationRun, list[EvaluationResult]]:
    cfg = settings or get_settings()
    provider_key, model_version = _translation_model_version(cfg)
    provider = PROVIDERS.get(provider_key)
    if not provider:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Unsupported TRANSLATION_PROVIDER '{provider_key}'.",
        )

    # Reject missing credentials upfront for keyed providers instead of running empty loops
    if provider_key == "openai" and not cfg.OPENAI_API_KEY.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Translation evaluation cannot run: OPENAI_API_KEY is missing in backend/.env.",
        )
    if provider_key == "google" and not cfg.GOOGLE_TRANSLATE_API_KEY.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Translation evaluation cannot run: GOOGLE_TRANSLATE_API_KEY is missing in backend/.env.",
        )
    if provider_key == "deepl" and not cfg.DEEPL_API_KEY.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Translation evaluation cannot run: DEEPL_API_KEY is missing in backend/.env.",
        )
    if provider_key == "libretranslate" and not cfg.LIBRETRANSLATE_URL.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Translation evaluation cannot run: LIBRETRANSLATE_URL is missing in backend/.env.",
        )

    cases = _select_translation_cases(
        language_pairs=language_pairs,
        length_buckets=length_buckets,
        categories=categories,
        max_cases=max_cases,
    )
    if not cases:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No supported translation benchmark cases matched the selected filters.",
        )

    sem = asyncio.Semaphore(max(1, min(concurrency, 5)))
    cache_hit_latencies: list[float] = []

    async def evaluate_case(case: TranslationBenchmarkCase) -> dict[str, Any]:
        async with sem:
            started = time.perf_counter()
            try:
                source_lang = resolve_language(case.source_language, allow_auto=False)
                target_lang = resolve_language(case.target_language, allow_auto=False)

                if bypass_cache:
                    t_prov_start = time.perf_counter()
                    tr = await provider.translate(case.input_text, source_lang, target_lang, cfg)
                    prov_ms = round((time.perf_counter() - t_prov_start) * 1000, 2)
                    cache_hit = False
                else:
                    tr = await translate_text(
                        text=case.input_text,
                        source_language=case.source_language,
                        target_language=case.target_language,
                        settings=cfg,
                    )
                    prov_ms = tr.provider_latency_ms
                    cache_hit = tr.cache_hit

                total_ms = round((time.perf_counter() - started) * 1000, 2)

                if measure_cache_hit and cache_service.is_enabled:
                    c_start = time.perf_counter()
                    cached_probe = await translate_text(
                        text=case.input_text,
                        source_language=case.source_language,
                        target_language=case.target_language,
                        settings=cfg,
                    )
                    if cached_probe.cache_hit:
                        cache_hit_latencies.append(round((time.perf_counter() - c_start) * 1000, 2))

                scores = await run_in_threadpool(
                    compute_translation_metrics,
                    tr.translated_text,
                    case.reference_text,
                    target_language=case.target_language,
                )

                return {
                    "category": case.category,
                    "text_length_bucket": case.length_bucket,
                    "source_language": case.source_language,
                    "target_language": case.target_language,
                    "input_text": case.input_text,
                    "reference_text": case.reference_text,
                    "predicted_text": tr.translated_text,
                    "bleu_score": scores["bleu"],
                    "chrf_score": scores["chrf"],
                    "ter_score": scores["ter"],
                    "semantic_similarity": scores["semantic_similarity"],
                    "comet_score": scores["comet"],
                    "latency_ms": total_ms,
                    "provider_latency_ms": prov_ms,
                    "cache_hit": cache_hit,
                    "provider": tr.provider,
                    "model_version": model_version,
                    "status": "passed",
                    "metadata": {
                        "case_id": case.case_id,
                        "notes": case.notes,
                        "similarity_method": "lexical_char_cosine",
                    },
                }
            except HTTPException as exc:
                total_ms = round((time.perf_counter() - started) * 1000, 2)
                detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
                return {
                    "category": case.category,
                    "text_length_bucket": case.length_bucket,
                    "source_language": case.source_language,
                    "target_language": case.target_language,
                    "input_text": case.input_text,
                    "reference_text": case.reference_text,
                    "predicted_text": None,
                    "latency_ms": total_ms,
                    "provider": provider_key,
                    "model_version": model_version,
                    "status": "provider_error",
                    "error_message": f"HTTP {exc.status_code}: {detail}",
                    "metadata": {"case_id": case.case_id, "notes": case.notes},
                }
            except Exception as exc:
                total_ms = round((time.perf_counter() - started) * 1000, 2)
                return {
                    "category": case.category,
                    "text_length_bucket": case.length_bucket,
                    "source_language": case.source_language,
                    "target_language": case.target_language,
                    "input_text": case.input_text,
                    "reference_text": case.reference_text,
                    "predicted_text": None,
                    "latency_ms": total_ms,
                    "provider": provider_key,
                    "model_version": model_version,
                    "status": "provider_error",
                    "error_message": str(exc),
                    "metadata": {"case_id": case.case_id, "notes": case.notes},
                }

    results_data = await asyncio.gather(*(evaluate_case(c) for c in cases))

    passed = [r for r in results_data if r["status"] == "passed"]
    failed = [r for r in results_data if r["status"] != "passed"]
    latencies = [r["latency_ms"] for r in results_data if r.get("latency_ms") is not None]
    latency_stats = compute_latency_stats(latencies)

    summary = {
        "total_cases": len(results_data),
        "completed_cases": len(passed),
        "failed_cases": len(failed),
        "failure_rate_pct": round((len(failed) / len(results_data)) * 100, 2),
        "avg_bleu": round(sum(r["bleu_score"] for r in passed) / len(passed), 2) if passed else None,
        "avg_chrf": round(sum(r["chrf_score"] for r in passed) / len(passed), 2) if passed else None,
        "avg_ter": round(sum(r["ter_score"] for r in passed) / len(passed), 2) if passed else None,
        "avg_semantic_similarity": round(sum(r["semantic_similarity"] for r in passed) / len(passed), 4) if passed else None,
        "comet_available": is_comet_available(),
        "latency": latency_stats,
        "cache_miss_avg_ms": latency_stats["avg_ms"] if bypass_cache else None,
        "cache_hit_avg_ms": round(sum(cache_hit_latencies) / len(cache_hit_latencies), 2) if cache_hit_latencies else None,
    }
    run_status = "completed" if not failed else ("partial" if passed else "failed")

    config = {
        "max_cases": max_cases,
        "concurrency": concurrency,
        "bypass_cache": bypass_cache,
        "measure_cache_hit": measure_cache_hit,
        "language_pairs": language_pairs,
        "length_buckets": length_buckets,
    }

    return await run_in_threadpool(
        _persist_run_and_results_sync,
        db,
        user_id=user_id,
        suite_type="translation",
        provider=provider_key,
        model_version=model_version,
        run_status=run_status,
        config=config,
        summary=summary,
        items=results_data,
    )


async def run_language_detection_evaluation(
    *,
    db: Session,
    user_id: int,
    categories: list[str] | None = None,
    max_cases: int = 14,
    include_code_switched: bool = True,
) -> tuple[EvaluationRun, list[EvaluationResult]]:
    cases = list(LANGUAGE_DETECTION_BENCHMARK_CASES)
    if not include_code_switched:
        cases = [c for c in cases if not c.is_code_switched]
    if categories:
        cats = {c.strip().lower() for c in categories if c.strip()}
        cases = [c for c in cases if c.category.lower() in cats]
    cases = cases[:max_cases]

    if not cases:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No language detection benchmark cases matched the filters.",
        )

    results_data: list[dict[str, Any]] = []
    for case in cases:
        started = time.perf_counter()
        detected, confidence, method, is_reliable = detect_language_with_meta(
            case.input_text
        )
        latency_ms = round((time.perf_counter() - started) * 1000, 4)
        is_correct = detected.name.lower() == case.expected_language.lower()

        results_data.append(
            {
                "category": case.category,
                "expected_language": case.expected_language,
                "detected_language": detected.name,
                "input_text": case.input_text,
                "reference_text": case.expected_language,
                "predicted_text": detected.name,
                "is_correct": is_correct,
                "confidence_score": confidence,
                "latency_ms": latency_ms,
                "provider_latency_ms": latency_ms,
                "provider": "hybrid_script_and_langdetect",
                "model_version": "detect_language_with_meta_v2",
                "status": "passed" if is_correct else "failed",
                "metadata": {
                    "case_id": case.case_id,
                    "is_code_switched": case.is_code_switched,
                    "method": method,
                    "is_reliable": is_reliable,
                    "notes": case.notes,
                },
            }
        )

    correct_count = sum(1 for r in results_data if r["is_correct"])
    latencies = [r["latency_ms"] for r in results_data]
    summary = {
        "total_cases": len(results_data),
        "correct_cases": correct_count,
        "incorrect_cases": len(results_data) - correct_count,
        "accuracy_pct": round((correct_count / len(results_data)) * 100, 2),
        "confidence_supported": True,
        "latency": compute_latency_stats(latencies),
    }

    return await run_in_threadpool(
        _persist_run_and_results_sync,
        db,
        user_id=user_id,
        suite_type="language_detection",
        provider="hybrid_script_and_langdetect",
        model_version="detect_language_with_meta_v2",
        run_status="completed",
        config={"max_cases": max_cases, "include_code_switched": include_code_switched},
        summary=summary,
        items=results_data,
    )


async def run_stt_evaluation(
    *,
    db: Session,
    user_id: int,
    raw_bytes: bytes,
    content_type: str | None,
    filename: str | None,
    reference_transcript: str,
    expected_language: str = "English",
    language_hint: str = "auto",
    condition: str = "clear",
    settings: Settings | None = None,
) -> tuple[EvaluationRun, list[EvaluationResult]]:
    cfg = settings or get_settings()
    if not is_stt_configured(cfg):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "STT evaluation cannot run because the Speech-to-Text provider is not configured. "
                "Set STT_API_KEY (or OPENAI_API_KEY), or point STT_BASE_URL to a local Whisper server in backend/.env."
            ),
        )

    clean_ref = (reference_transcript or "").strip()
    if not clean_ref:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A verified reference_transcript is required to measure WER and CER.",
        )

    expected_lang = resolve_language(expected_language, allow_auto=False)
    resolve_language(language_hint, allow_auto=True)
    provider = (cfg.STT_PROVIDER or "openai").strip().lower()
    model_version = cfg.STT_MODEL or ("nova-2" if provider == "deepgram" else "whisper-1")

    started = time.perf_counter()
    try:
        stt = await transcribe_audio_bytes(
            raw_bytes=raw_bytes,
            content_type=content_type,
            filename=filename,
            language=language_hint,
            settings=cfg,
        )
        metrics = compute_stt_metrics(stt.text, clean_ref)
        detected_lang = stt.detected_language or stt.language
        lang_correct = detected_lang.lower() == expected_lang.name.lower()

        item = {
            "category": condition or "clear",
            "source_language": language_hint,
            "expected_language": expected_lang.name,
            "detected_language": detected_lang,
            "input_text": filename or "uploaded-audio",
            "reference_text": clean_ref,
            "predicted_text": stt.text,
            "wer_score": metrics["wer"],
            "cer_score": metrics["cer"],
            "is_correct": lang_correct,
            "audio_bytes_count": len(raw_bytes),
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "provider_latency_ms": stt.stt_latency_ms,
            "provider": stt.provider,
            "model_version": model_version,
            "status": "passed",
            "metadata": {
                "condition": condition,
                "duration_seconds": stt.duration_seconds,
                "filename": filename,
                "mime_type": content_type,
            },
        }
        run_status = "completed"
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        item = {
            "category": condition or "clear",
            "source_language": language_hint,
            "expected_language": expected_lang.name,
            "input_text": filename or "uploaded-audio",
            "reference_text": clean_ref,
            "audio_bytes_count": len(raw_bytes),
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "provider": provider,
            "model_version": model_version,
            "status": "provider_error",
            "error_message": f"HTTP {exc.status_code}: {detail}",
            "metadata": {"condition": condition, "filename": filename},
        }
        run_status = "failed"

    passed = item["status"] == "passed"
    summary = {
        "total_cases": 1,
        "completed_cases": 1 if passed else 0,
        "failed_cases": 0 if passed else 1,
        "avg_wer": item.get("wer_score"),
        "avg_cer": item.get("cer_score"),
        "language_detection_accuracy_pct": (100.0 if item.get("is_correct") else 0.0) if passed else None,
        "latency": compute_latency_stats([item["latency_ms"]]),
    }

    return await run_in_threadpool(
        _persist_run_and_results_sync,
        db,
        user_id=user_id,
        suite_type="stt",
        provider=provider,
        model_version=model_version,
        run_status=run_status,
        config={"condition": condition, "language_hint": language_hint},
        summary=summary,
        items=[item],
    )


async def run_tts_evaluation(
    *,
    db: Session,
    user_id: int,
    languages: list[str] | None = None,
    max_cases: int = 6,
    concurrency: int = 2,
    settings: Settings | None = None,
) -> tuple[EvaluationRun, list[EvaluationResult]]:
    cfg = settings or get_settings()
    if not is_tts_configured(cfg):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"TTS evaluation cannot run: {cfg.TTS_PROVIDER} credentials are not configured.",
        )

    cases = list(TTS_BENCHMARK_CASES)
    if languages:
        wanted = {lang.strip().lower() for lang in languages if lang.strip()}
        cases = [c for c in cases if c.language.lower() in wanted]
    cases = cases[:max_cases]

    if not cases:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No supported TTS benchmark cases matched the requested languages.",
        )

    provider = (cfg.TTS_PROVIDER or "edge").strip().lower()
    model_version = cfg.TTS_MODEL if provider == "openai" else provider
    sem = asyncio.Semaphore(max(1, min(concurrency, 4)))

    async def eval_tts(case) -> dict[str, Any]:
        async with sem:
            started = time.perf_counter()
            try:
                tts = await synthesize_speech(
                    text=case.text,
                    language=case.language,
                    voice=case.voice_id if provider == "edge" else None,
                    settings=cfg,
                )
                total_ms = round((time.perf_counter() - started) * 1000, 2)
                format_ok = is_valid_mp3_bytes(tts.audio_bytes)
                voice_ok = (
                    (tts.voice_id == case.voice_id)
                    if (provider == "edge" and case.voice_id)
                    else bool(tts.voice_id)
                )
                ok = format_ok and len(tts.audio_bytes) > 0 and voice_ok
                audio_preview_b64 = base64.b64encode(tts.audio_bytes).decode("ascii")

                return {
                    "category": case.category,
                    "expected_language": case.language,
                    "detected_language": tts.language,
                    "input_text": case.text,
                    "predicted_text": f"Generated {len(tts.audio_bytes)} bytes ({tts.mime_type})",
                    "voice_id": tts.voice_id,
                    "audio_format_valid": format_ok,
                    "audio_bytes_count": len(tts.audio_bytes),
                    "is_correct": ok,
                    "latency_ms": total_ms,
                    "provider_latency_ms": tts.tts_latency_ms,
                    "provider": tts.provider,
                    "model_version": model_version,
                    "status": "passed" if ok else "failed",
                    "metadata": {
                        "case_id": case.case_id,
                        "mime_type": tts.mime_type,
                        "voice_matched": voice_ok,
                        "pronunciation_note": "Human listening review required for naturalness/pronunciation.",
                        "audio_base64": audio_preview_b64 if len(audio_preview_b64) <= 180000 else None,
                    },
                }
            except HTTPException as exc:
                total_ms = round((time.perf_counter() - started) * 1000, 2)
                detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
                return {
                    "category": case.category,
                    "expected_language": case.language,
                    "input_text": case.text,
                    "voice_id": case.voice_id,
                    "audio_format_valid": False,
                    "audio_bytes_count": 0,
                    "is_correct": False,
                    "latency_ms": total_ms,
                    "provider": provider,
                    "model_version": model_version,
                    "status": "provider_error",
                    "error_message": f"HTTP {exc.status_code}: {detail}",
                    "metadata": {"case_id": case.case_id},
                }

    results_data = await asyncio.gather(*(eval_tts(c) for c in cases))
    passed = [r for r in results_data if r["status"] == "passed"]
    failed = [r for r in results_data if r["status"] != "passed"]
    latencies = [r["latency_ms"] for r in results_data if r.get("latency_ms") is not None]

    summary = {
        "total_cases": len(results_data),
        "completed_cases": len(passed),
        "failed_cases": len(failed),
        "generation_success_pct": round((len(passed) / len(results_data)) * 100, 2),
        "latency": compute_latency_stats(latencies),
    }
    run_status = "completed" if not failed else ("partial" if passed else "failed")

    return await run_in_threadpool(
        _persist_run_and_results_sync,
        db,
        user_id=user_id,
        suite_type="tts",
        provider=provider,
        model_version=model_version,
        run_status=run_status,
        config={"max_cases": max_cases, "concurrency": concurrency, "languages": languages},
        summary=summary,
        items=results_data,
    )


def query_evaluation_results_sync(
    db: Session,
    *,
    user_id: int,
    suite_type: str | None = None,
    status_filter: str | None = None,
    language: str | None = None,
    category: str | None = None,
    length_bucket: str | None = None,
    search: str | None = None,
    run_id: str | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[EvaluationResult], int]:
    q = db.query(EvaluationResult).filter(EvaluationResult.user_id == user_id)

    if suite_type:
        q = q.filter(EvaluationResult.suite_type == suite_type)
    if status_filter:
        q = q.filter(EvaluationResult.status == status_filter)
    if category:
        q = q.filter(EvaluationResult.category == category)
    if length_bucket:
        q = q.filter(EvaluationResult.text_length_bucket == length_bucket)
    if run_id:
        q = q.filter(EvaluationResult.run_id == run_id)
    if language:
        like_lang = f"%{language.strip()}%"
        q = q.filter(
            or_(
                EvaluationResult.source_language.ilike(like_lang),
                EvaluationResult.target_language.ilike(like_lang),
                EvaluationResult.expected_language.ilike(like_lang),
            )
        )
    if search and search.strip():
        pat = f"%{search.strip()}%"
        q = q.filter(
            or_(
                EvaluationResult.input_text.ilike(pat),
                EvaluationResult.reference_text.ilike(pat),
                EvaluationResult.predicted_text.ilike(pat),
                EvaluationResult.category.ilike(pat),
                EvaluationResult.error_message.ilike(pat),
            )
        )

    total = q.count()

    sort_map = {
        "created_at": EvaluationResult.created_at,
        "bleu_score": EvaluationResult.bleu_score,
        "chrf_score": EvaluationResult.chrf_score,
        "ter_score": EvaluationResult.ter_score,
        "semantic_similarity": EvaluationResult.semantic_similarity,
        "wer_score": EvaluationResult.wer_score,
        "cer_score": EvaluationResult.cer_score,
        "latency_ms": EvaluationResult.latency_ms,
    }
    sort_col = sort_map.get(sort_by, EvaluationResult.created_at)
    order_fn = asc if sort_dir.lower() == "asc" else desc
    items = q.order_by(order_fn(sort_col), desc(EvaluationResult.id)).offset(offset).limit(limit).all()
    return items, total


def build_evaluation_summary_sync(db: Session, *, user_id: int) -> dict[str, Any]:
    cfg = get_settings()
    rows = (
        db.query(EvaluationResult)
        .filter(EvaluationResult.user_id == user_id)
        .order_by(EvaluationResult.created_at.desc())
        .all()
    )
    runs = (
        db.query(EvaluationRun)
        .filter(EvaluationRun.user_id == user_id)
        .order_by(EvaluationRun.created_at.desc())
        .limit(20)
        .all()
    )

    total_cases = len(rows)
    completed_cases = sum(1 for r in rows if r.status == "passed")
    provider_errors = sum(1 for r in rows if r.status == "provider_error")
    model_failures = sum(1 for r in rows if r.status == "failed")
    failed_cases = provider_errors + model_failures

    all_latencies = [r.latency_ms for r in rows if r.latency_ms is not None]

    # Translation stats
    tr_rows = [r for r in rows if r.suite_type == "translation"]
    tr_ok = [r for r in tr_rows if r.status == "passed" and r.bleu_score is not None]
    tr_err = [r for r in tr_rows if r.status != "passed"]

    # Language pair breakdown
    pair_groups: dict[str, list[EvaluationResult]] = {}
    for r in tr_rows:
        pair = f"{r.source_language} → {r.target_language}"
        pair_groups.setdefault(pair, []).append(r)

    pair_breakdown = []
    for pair, items in sorted(pair_groups.items()):
        ok_items = [i for i in items if i.status == "passed" and i.bleu_score is not None]
        lats = [i.latency_ms for i in items if i.latency_ms is not None]
        pair_breakdown.append(
            {
                "pair": pair,
                "total": len(items),
                "completed": len(ok_items),
                "failed": len(items) - len(ok_items),
                "avg_bleu": round(sum(i.bleu_score for i in ok_items) / len(ok_items), 2) if ok_items else None,
                "avg_chrf": round(sum(i.chrf_score for i in ok_items) / len(ok_items), 2) if ok_items else None,
                "avg_ter": round(sum(i.ter_score for i in ok_items) / len(ok_items), 2) if ok_items else None,
                "avg_similarity": round(sum(i.semantic_similarity for i in ok_items) / len(ok_items), 4) if ok_items else None,
                "latency": compute_latency_stats(lats),
            }
        )

    # Length bucket breakdown
    length_breakdown = []
    for bucket in ("short", "medium", "long"):
        b_items = [r for r in tr_rows if r.text_length_bucket == bucket]
        if not b_items:
            continue
        ok_items = [i for i in b_items if i.status == "passed" and i.bleu_score is not None]
        lats = [i.latency_ms for i in b_items if i.latency_ms is not None]
        length_breakdown.append(
            {
                "bucket": bucket,
                "total": len(b_items),
                "completed": len(ok_items),
                "failed": len(b_items) - len(ok_items),
                "avg_bleu": round(sum(i.bleu_score for i in ok_items) / len(ok_items), 2) if ok_items else None,
                "avg_chrf": round(sum(i.chrf_score for i in ok_items) / len(ok_items), 2) if ok_items else None,
                "latency": compute_latency_stats(lats),
            }
        )

    # STT stats
    stt_rows = [r for r in rows if r.suite_type == "stt"]
    stt_ok = [r for r in stt_rows if r.status == "passed" and r.wer_score is not None]
    stt_lang_ok = [r for r in stt_ok if r.is_correct]

    # Language Detection stats
    ld_rows = [r for r in rows if r.suite_type == "language_detection"]
    ld_correct = [r for r in ld_rows if r.is_correct]

    # TTS stats
    tts_rows = [r for r in rows if r.suite_type == "tts"]
    tts_ok = [r for r in tts_rows if r.status == "passed"]

    tr_provider, tr_model = _translation_model_version(cfg)

    return {
        "overview": {
            "total_cases": total_cases,
            "completed_cases": completed_cases,
            "failed_cases": failed_cases,
            "model_failures": model_failures,
            "provider_errors": provider_errors,
            "failure_rate_pct": round((failed_cases / total_cases) * 100, 2) if total_cases else 0.0,
            "runs_count": len(runs),
        },
        "translation_metrics": {
            "total": len(tr_rows),
            "completed": len(tr_ok),
            "provider_errors": len(tr_err),
            "avg_bleu": round(sum(r.bleu_score for r in tr_ok) / len(tr_ok), 2) if tr_ok else None,
            "avg_chrf": round(sum(r.chrf_score for r in tr_ok) / len(tr_ok), 2) if tr_ok else None,
            "avg_ter": round(sum(r.ter_score for r in tr_ok) / len(tr_ok), 2) if tr_ok else None,
            "avg_semantic_similarity": round(sum(r.semantic_similarity for r in tr_ok) / len(tr_ok), 4) if tr_ok else None,
            "comet_score": None,
            "comet_available": is_comet_available(),
            "latency": compute_latency_stats([r.latency_ms for r in tr_rows if r.latency_ms is not None]),
        },
        "stt_metrics": {
            "total": len(stt_rows),
            "completed": len(stt_ok),
            "provider_errors": len(stt_rows) - len(stt_ok),
            "avg_wer": round(sum(r.wer_score for r in stt_ok) / len(stt_ok), 4) if stt_ok else None,
            "avg_cer": round(sum(r.cer_score for r in stt_ok) / len(stt_ok), 4) if stt_ok else None,
            "language_detection_accuracy_pct": round((len(stt_lang_ok) / len(stt_ok)) * 100, 2) if stt_ok else None,
            "latency": compute_latency_stats([r.latency_ms for r in stt_rows if r.latency_ms is not None]),
        },
        "language_detection_metrics": {
            "total": len(ld_rows),
            "correct": len(ld_correct),
            "incorrect": len(ld_rows) - len(ld_correct),
            "accuracy_pct": round((len(ld_correct) / len(ld_rows)) * 100, 2) if ld_rows else None,
            "confidence_supported": False,
            "latency": compute_latency_stats([r.latency_ms for r in ld_rows if r.latency_ms is not None]),
        },
        "tts_metrics": {
            "total": len(tts_rows),
            "completed": len(tts_ok),
            "failed": len(tts_rows) - len(tts_ok),
            "generation_success_pct": round((len(tts_ok) / len(tts_rows)) * 100, 2) if tts_rows else None,
            "latency": compute_latency_stats([r.latency_ms for r in tts_rows if r.latency_ms is not None]),
        },
        "latency_stats": compute_latency_stats(all_latencies),
        "language_pair_breakdown": pair_breakdown,
        "length_bucket_breakdown": length_breakdown,
        "recent_runs": [serialize_eval_run(r) for r in runs],
        "readiness": {
            "translation_provider": tr_provider,
            "translation_model": tr_model,
            "stt_provider": cfg.STT_PROVIDER,
            "stt_model": cfg.STT_MODEL,
            "stt_configured": is_stt_configured(cfg),
            "tts_provider": cfg.TTS_PROVIDER,
            "tts_configured": is_tts_configured(cfg),
            "redis_cache_active": cache_service.is_enabled,
            "supported_languages_count": len(list_languages(include_auto=False)),
            "stt_conditions": STT_BENCHMARK_CONDITIONS,
        },
        "unsupported_language_directions": UNSUPPORTED_LANGUAGE_DIRECTIONS,
        "human_evaluation_required": [
            "Idiom, cultural nuance, politeness register, and ambiguous meaning resolution in translations",
            "TTS pronunciation clarity, prosody, stress, and naturalness via human listening review",
            "Code-switched / Romanized multilingual inputs not distinguishable by script range alone",
        ],
        "methodology_notes": [
            "BLEU, chrF, TER, and lexical cosine similarity are displayed separately and never combined into a single percentage accuracy.",
            "Automated n-gram metrics can penalize valid paraphrases and cannot guarantee semantic equivalence or cultural appropriateness.",
            "COMET scoring is shown as unavailable unless a compatible neural COMET model is installed.",
            "Provider/network failures (status=provider_error) are tracked separately from model quality metrics.",
        ],
    }


def export_evaluation_csv(rows: list[EvaluationResult]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "run_id",
            "suite_type",
            "category",
            "length_bucket",
            "source_language",
            "target_language",
            "expected_language",
            "detected_language",
            "input_text",
            "reference_text",
            "predicted_text",
            "bleu_score",
            "chrf_score",
            "ter_score",
            "semantic_similarity",
            "wer_score",
            "cer_score",
            "is_correct",
            "audio_format_valid",
            "audio_bytes_count",
            "voice_id",
            "latency_ms",
            "provider_latency_ms",
            "cache_hit",
            "provider",
            "model_version",
            "status",
            "error_message",
            "created_at",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r.id,
                r.run_id,
                r.suite_type,
                r.category,
                r.text_length_bucket or "",
                r.source_language or "",
                r.target_language or "",
                r.expected_language or "",
                r.detected_language or "",
                r.input_text or "",
                r.reference_text or "",
                r.predicted_text or "",
                r.bleu_score if r.bleu_score is not None else "",
                r.chrf_score if r.chrf_score is not None else "",
                r.ter_score if r.ter_score is not None else "",
                r.semantic_similarity if r.semantic_similarity is not None else "",
                r.wer_score if r.wer_score is not None else "",
                r.cer_score if r.cer_score is not None else "",
                r.is_correct if r.is_correct is not None else "",
                r.audio_format_valid if r.audio_format_valid is not None else "",
                r.audio_bytes_count if r.audio_bytes_count is not None else "",
                r.voice_id or "",
                r.latency_ms if r.latency_ms is not None else "",
                r.provider_latency_ms if r.provider_latency_ms is not None else "",
                r.cache_hit,
                r.provider or "",
                r.model_version or "",
                r.status,
                r.error_message or "",
                r.created_at.isoformat() if r.created_at else "",
            ]
        )
    return output.getvalue()
