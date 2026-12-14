from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.data.evaluation_benchmarks import serialize_benchmarks_catalog
from app.database import get_db
from app.models.evaluation import EvaluationResult, EvaluationRun
from app.models.user import User
from app.schemas.evaluation import (
    EvaluationResultResponse,
    EvaluationResultsListResponse,
    EvaluationRunExecutionResponse,
    EvaluationRunResponse,
    EvaluationSummaryResponse,
    LanguageDetectionEvalRunRequest,
    TranslationEvalRunRequest,
    TtsEvalRunRequest,
)
from app.schemas.history import MessageResponse
from app.services.evaluation_service import (
    build_evaluation_summary_sync,
    export_evaluation_csv,
    query_evaluation_results_sync,
    run_language_detection_evaluation,
    run_stt_evaluation,
    run_translation_evaluation,
    run_tts_evaluation,
    serialize_eval_result,
    serialize_eval_run,
)
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/api/evaluation", tags=["Model Evaluation"])


@router.get("/datasets")
async def get_evaluation_datasets(
    _current_user: User = Depends(get_current_user),
):
    return serialize_benchmarks_catalog()


@router.post("/translation/run", response_model=EvaluationRunExecutionResponse)
async def evaluate_translation(
    payload: TranslationEvalRunRequest = TranslationEvalRunRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run, rows = await run_translation_evaluation(
        db=db,
        user_id=current_user.id,
        language_pairs=payload.language_pairs,
        length_buckets=payload.length_buckets,
        categories=payload.categories,
        max_cases=payload.max_cases,
        concurrency=payload.concurrency,
        bypass_cache=payload.bypass_cache,
        measure_cache_hit=payload.measure_cache_hit,
    )
    return EvaluationRunExecutionResponse(
        run=EvaluationRunResponse(**serialize_eval_run(run)),
        results=[EvaluationResultResponse(**serialize_eval_result(r)) for r in rows],
    )


@router.post("/stt/run", response_model=EvaluationRunExecutionResponse)
async def evaluate_stt(
    audio: UploadFile = File(...),
    reference_transcript: str = Form(...),
    expected_language: str = Form(default="English"),
    language_hint: str = Form(default="auto"),
    condition: str = Form(default="clear"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    raw_bytes = await audio.read()
    run, rows = await run_stt_evaluation(
        db=db,
        user_id=current_user.id,
        raw_bytes=raw_bytes,
        content_type=audio.content_type,
        filename=audio.filename,
        reference_transcript=reference_transcript,
        expected_language=expected_language,
        language_hint=language_hint,
        condition=condition,
    )
    return EvaluationRunExecutionResponse(
        run=EvaluationRunResponse(**serialize_eval_run(run)),
        results=[EvaluationResultResponse(**serialize_eval_result(r)) for r in rows],
    )


@router.post("/language-detection/run", response_model=EvaluationRunExecutionResponse)
async def evaluate_language_detection(
    payload: LanguageDetectionEvalRunRequest = LanguageDetectionEvalRunRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run, rows = await run_language_detection_evaluation(
        db=db,
        user_id=current_user.id,
        categories=payload.categories,
        max_cases=payload.max_cases,
        include_code_switched=payload.include_code_switched,
    )
    return EvaluationRunExecutionResponse(
        run=EvaluationRunResponse(**serialize_eval_run(run)),
        results=[EvaluationResultResponse(**serialize_eval_result(r)) for r in rows],
    )


@router.post("/tts/run", response_model=EvaluationRunExecutionResponse)
async def evaluate_tts(
    payload: TtsEvalRunRequest = TtsEvalRunRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run, rows = await run_tts_evaluation(
        db=db,
        user_id=current_user.id,
        languages=payload.languages,
        max_cases=payload.max_cases,
        concurrency=payload.concurrency,
    )
    return EvaluationRunExecutionResponse(
        run=EvaluationRunResponse(**serialize_eval_run(run)),
        results=[EvaluationResultResponse(**serialize_eval_result(r)) for r in rows],
    )


@router.get("/summary", response_model=EvaluationSummaryResponse)
async def get_evaluation_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    summary = await run_in_threadpool(
        build_evaluation_summary_sync,
        db,
        user_id=current_user.id,
    )
    return EvaluationSummaryResponse(**summary)


@router.get("/results", response_model=EvaluationResultsListResponse)
async def list_evaluation_results(
    suite_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    language: str | None = Query(default=None),
    category: str | None = Query(default=None),
    length_bucket: str | None = Query(default=None),
    search: str | None = Query(default=None),
    run_id: str | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows, total = await run_in_threadpool(
        query_evaluation_results_sync,
        db,
        user_id=current_user.id,
        suite_type=suite_type,
        status_filter=status_filter,
        language=language,
        category=category,
        length_bucket=length_bucket,
        search=search,
        run_id=run_id,
        sort_by=sort_by,
        sort_dir=sort_dir,
        limit=limit,
        offset=offset,
    )
    return EvaluationResultsListResponse(
        items=[EvaluationResultResponse(**serialize_eval_result(r)) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/export")
async def export_evaluation_results(
    format: str = Query(default="csv", pattern="^(csv|json)$"),
    suite_type: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows, _total = await run_in_threadpool(
        query_evaluation_results_sync,
        db,
        user_id=current_user.id,
        suite_type=suite_type,
        limit=200,
        offset=0,
    )

    if format == "json":
        import json

        payload = json.dumps(
            [serialize_eval_result(r) for r in rows],
            default=str,
            indent=2,
            ensure_ascii=False,
        )
        return Response(
            content=payload,
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="omnilang-evaluation-results.json"'},
        )

    csv_text = export_evaluation_csv(rows)
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="omnilang-evaluation-results.csv"'},
    )


@router.get("/results/{test_id}", response_model=EvaluationResultResponse)
async def get_evaluation_result_detail(
    test_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _get_one():
        return (
            db.query(EvaluationResult)
            .filter(
                EvaluationResult.id == test_id,
                EvaluationResult.user_id == current_user.id,
            )
            .first()
        )

    row = await run_in_threadpool(_get_one)
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation result not found.",
        )
    return EvaluationResultResponse(**serialize_eval_result(row))


@router.delete("/results/{test_id}", response_model=MessageResponse)
async def delete_evaluation_result(
    test_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _delete_one():
        row = (
            db.query(EvaluationResult)
            .filter(
                EvaluationResult.id == test_id,
                EvaluationResult.user_id == current_user.id,
            )
            .first()
        )
        if not row:
            return False
        db.delete(row)
        db.commit()
        return True

    deleted = await run_in_threadpool(_delete_one)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation result not found.",
        )
    return MessageResponse(message="Evaluation result deleted.")


@router.delete("/runs/{run_id}", response_model=MessageResponse)
async def delete_evaluation_run(
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def _delete_run():
        run = (
            db.query(EvaluationRun)
            .filter(
                EvaluationRun.id == run_id,
                EvaluationRun.user_id == current_user.id,
            )
            .first()
        )
        if not run:
            return False
        db.delete(run)
        db.commit()
        return True

    deleted = await run_in_threadpool(_delete_run)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation run not found.",
        )
    return MessageResponse(message="Evaluation run deleted.")
