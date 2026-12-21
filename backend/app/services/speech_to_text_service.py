
import asyncio
from dataclasses import dataclass
import importlib.util
import logging
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status
import httpx

from app.config import ENV_FILE, Settings, get_settings
from app.services.language_service import resolve_language
from app.utils.http_client import get_http_client

logger = logging.getLogger("uvicorn.error")

ALLOWED_AUDIO_MIME_TYPES = {
    "audio/webm": ".webm",
    "video/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".mp4",
    "audio/m4a": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/aac": ".aac",
    "audio/flac": ".flac",
}

EXT_TO_AUDIO_MIME = {
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".mp4": "audio/mp4",
    ".m4a": "audio/m4a",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
}


@dataclass
class SttResult:
    text: str
    language: str
    detected_language: str | None
    provider: str
    duration_seconds: float | None
    stt_latency_ms: float


# Faster-Whisper model is loaded once and reused.
_faster_whisper_model = None
_faster_whisper_model_key = None
_faster_whisper_lock = threading.Lock()


def normalize_audio_mime(content_type: str | None) -> str:
    return (content_type or "").split(";")[0].strip().lower()


def validate_audio_payload(
    raw_bytes: bytes,
    content_type: str | None,
    settings: Settings,
    filename: str | None = None,
) -> tuple[str, str]:
    base_mime = normalize_audio_mime(content_type)
    if base_mime in ("", "application/octet-stream") and filename:
        inferred = EXT_TO_AUDIO_MIME.get(Path(filename).suffix.lower(), "")
        if inferred:
            base_mime = inferred

    if base_mime not in ALLOWED_AUDIO_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"Unsupported audio format '{base_mime or 'unknown'}'. "
                "Supported formats: WebM, OGG, WAV, MP3, MP4/M4A, AAC, FLAC."
            ),
        )

    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Recorded audio is empty. Please speak clearly and try again.",
        )

    if len(raw_bytes) > settings.max_audio_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=(
                f"Audio upload exceeds maximum allowed size "
                f"of {settings.MAX_AUDIO_UPLOAD_MB} MB."
            ),
        )

    return base_mime, ALLOWED_AUDIO_MIME_TYPES[base_mime]


def _is_local_whisper_url(base_url: str) -> bool:
    lowered = (base_url or "").strip().lower()
    return bool(
        lowered
        and ("localhost" in lowered or "127.0.0.1" in lowered)
    )


def _faster_whisper_available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def is_stt_configured(settings: Settings | None = None) -> bool:
    cfg = settings or get_settings()
    provider = (cfg.STT_PROVIDER or "openai").strip().lower()

    if provider == "faster_whisper":
        return _faster_whisper_available()

    if provider in ("openai", "whisper_api"):
        if cfg.effective_stt_api_key:
            return True
        return _is_local_whisper_url(cfg.effective_stt_base_url)

    if provider == "deepgram":
        return bool(cfg.effective_stt_api_key)

    return False


def get_stt_diagnostics(settings: Settings | None = None) -> dict:
    cfg = settings or get_settings()
    provider = (cfg.STT_PROVIDER or "openai").strip().lower()

    has_key = bool(cfg.effective_stt_api_key)
    local_server = _is_local_whisper_url(cfg.effective_stt_base_url)

    if provider == "faster_whisper":
        model = cfg.STT_MODEL_SIZE
        initialized = _faster_whisper_available()

        detail = (
            f"Faster-Whisper ({model}) is available. "
            f"Device={cfg.STT_DEVICE}, "
            f"Compute={cfg.STT_COMPUTE_TYPE}, "
            f"Beam size={cfg.STT_BEAM_SIZE}. "
            "Model loads locally on the first transcription request."
            if initialized
            else (
                "Faster-Whisper is not installed. "
                "Install it using: pip install faster-whisper"
            )
        )

    elif provider in ("openai", "whisper_api"):
        model = (cfg.STT_MODEL or "whisper-1").strip()
        initialized = has_key or local_server

        if has_key:
            detail = (
                f"OpenAI Whisper ({model}) initialized using "
                f"{cfg.stt_api_key_source}."
            )
        elif local_server:
            detail = (
                f"Local Whisper-compatible server configured at "
                f"{cfg.effective_stt_base_url}."
            )
        else:
            detail = (
                "Speech-to-Text provider is not configured. "
                "Set STT_API_KEY or configure a local Whisper server."
            )

    elif provider == "deepgram":
        model = cfg.STT_MODEL or "nova-2"
        initialized = has_key
        detail = (
            f"Deepgram STT ({model}) initialized."
            if has_key
            else "Deepgram STT requires STT_API_KEY."
        )

    else:
        model = cfg.STT_MODEL
        initialized = False
        detail = f"Unsupported STT_PROVIDER '{provider}'."

    return {
        "stt_provider": provider,
        "stt_model": model,
        "api_key_configured": has_key,
        "api_key_source": cfg.stt_api_key_source,
        "local_server_configured": local_server,
        "provider_initialized": initialized,
        "env_file": str(ENV_FILE),
        "env_file_exists": ENV_FILE.exists(),
        "detail": detail,
    }


def initialize_stt_provider(settings: Settings | None = None) -> dict:
    diag = get_stt_diagnostics(settings)

    if diag["provider_initialized"]:
        logger.info(
            "OMNILANG STT initialized: provider=%s model=%s env_file=%s",
            diag["stt_provider"],
            diag["stt_model"],
            diag["env_file"],
        )
    else:
        logger.warning(
            "OMNILANG STT not initialized: provider=%s model=%s "
            "env_file=%s (exists=%s) | %s",
            diag["stt_provider"],
            diag["stt_model"],
            diag["env_file"],
            diag["env_file_exists"],
            diag["detail"],
        )

    return diag


def _create_temp_audio_path(ext: str, settings: Settings) -> Path:
    base_dir = (
        Path(settings.TEMP_AUDIO_DIR)
        if settings.TEMP_AUDIO_DIR
        else Path(tempfile.gettempdir()) / "omnilang_voice_tmp"
    )

    base_dir.mkdir(parents=True, exist_ok=True)
    # Remove orphaned stt_* temp files older than 1 hour cleanly
    cutoff = time.time() - 3600
    try:
        for old_file in base_dir.glob("stt_*"):
            if old_file.is_file() and old_file.stat().st_mtime < cutoff:
                old_file.unlink(missing_ok=True)
    except OSError:
        pass
    return base_dir / f"stt_{uuid4().hex}{ext}"


def _get_faster_whisper_model(settings: Settings):
    global _faster_whisper_model
    global _faster_whisper_model_key

    model_key = (
        settings.STT_MODEL_SIZE,
        settings.STT_DEVICE,
        settings.STT_COMPUTE_TYPE,
    )

    with _faster_whisper_lock:
        if (
            _faster_whisper_model is not None
            and _faster_whisper_model_key == model_key
        ):
            return _faster_whisper_model

        try:
            from faster_whisper import WhisperModel

            cpu_threads = min(4, max(1, os.cpu_count() or 2))
            logger.info(
                "Loading Faster-Whisper model: size=%s device=%s compute=%s threads=%d",
                settings.STT_MODEL_SIZE,
                settings.STT_DEVICE,
                settings.STT_COMPUTE_TYPE,
                cpu_threads,
            )

            model = WhisperModel(
                settings.STT_MODEL_SIZE,
                device=settings.STT_DEVICE,
                compute_type=settings.STT_COMPUTE_TYPE,
                cpu_threads=cpu_threads,
            )

            _faster_whisper_model = model
            _faster_whisper_model_key = model_key

            logger.info("Faster-Whisper model loaded successfully.")

            return model

        except Exception as exc:
            logger.exception("Faster-Whisper model loading failed.")

            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Could not load the Faster-Whisper model. "
                    "Check the model configuration and backend logs."
                ),
            ) from exc


def _transcode_to_wav_sync(input_path: str, output_wav_path: str) -> None:
    import av

    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    with av.open(input_path) as in_container:
        audio_streams = [s for s in in_container.streams if s.type == "audio"]
        if not audio_streams:
            raise ValueError("Uploaded file contains no audio stream.")
        with av.open(output_wav_path, mode="w") as out_container:
            out_stream = out_container.add_stream("pcm_s16le", rate=16000, layout="mono")
            for frame in in_container.decode(audio_streams[0]):
                for resampled in resampler.resample(frame):
                    for packet in out_stream.encode(resampled):
                        out_container.mux(packet)
            for packet in out_stream.encode(None):
                out_container.mux(packet)


def _transcribe_with_vad_fallback(
    model, audio_path: str, language_code: str | None, settings: Settings
) -> tuple[str, str | None, float | None]:
    for use_vad in (True, False):
        try:
            segments, info = model.transcribe(
                audio_path,
                language=language_code,
                beam_size=settings.STT_BEAM_SIZE,
                vad_filter=use_vad,
            )
            transcript_parts = [
                segment.text.strip()
                for segment in segments
                if segment.text and segment.text.strip()
            ]
            text = " ".join(transcript_parts).strip()
            if text or not use_vad:
                return (
                    text,
                    info.language,
                    float(info.duration) if info.duration is not None else None,
                )
        except Exception as exc:
            if not use_vad:
                raise exc
            logger.debug("VAD pass failed (%s); retrying without VAD.", exc)
    return "", None, None


def _run_faster_whisper(
    audio_path: str,
    language_code: str | None,
    settings: Settings,
) -> tuple[str, str | None, float | None]:
    model = _get_faster_whisper_model(settings)

    try:
        return _transcribe_with_vad_fallback(model, audio_path, language_code, settings)
    except Exception as first_exc:
        # Attempt clean PyAV transcode to 16kHz PCM WAV (fixes headerless browser WebM/MP4 edge cases)
        wav_path = str(Path(audio_path).with_suffix(".converted.wav"))
        try:
            _transcode_to_wav_sync(audio_path, wav_path)
            return _transcribe_with_vad_fallback(model, wav_path, language_code, settings)
        except Exception as second_exc:
            logger.warning(
                "Faster-Whisper could not process audio (direct=%s, wav=%s)",
                first_exc,
                second_exc,
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Audio file could not be decoded for speech recognition. "
                    "Please record clearly or upload a valid WebM, WAV, MP3, OGG, or M4A file."
                ),
            ) from second_exc
        finally:
            try:
                Path(wav_path).unlink(missing_ok=True)
            except OSError:
                pass


async def _transcribe_faster_whisper(
    *,
    raw_bytes: bytes,
    ext: str,
    language_code: str | None,
    settings: Settings,
) -> tuple[str, str | None, float | None]:

    if not _faster_whisper_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Faster-Whisper is not installed in the backend environment.",
        )

    audio_path = _create_temp_audio_path(ext, settings)

    try:
        audio_path.write_bytes(raw_bytes)

        return await asyncio.to_thread(
            _run_faster_whisper,
            str(audio_path),
            language_code,
            settings,
        )

    finally:
        try:
            if audio_path.exists():
                audio_path.unlink()
        except OSError:
            logger.warning("Could not remove temporary audio file.")


def _sanitize_provider_message(raw_text: str) -> str:
    cleaned = re.sub(
        r"sk-[A-Za-z0-9_-]{8,}",
        "[REDACTED_KEY]",
        raw_text or "",
    )
    return cleaned.strip()[:250]


def _extract_provider_error(
    response: httpx.Response,
) -> tuple[str, str, str]:
    err_code = ""
    err_type = ""
    err_msg = ""

    try:
        payload = response.json()
    except ValueError:
        return "", "", _sanitize_provider_message(response.text)

    if isinstance(payload, dict):
        nested = payload.get("error")

        if isinstance(nested, dict):
            err_code = str(nested.get("code") or "").strip().lower()
            err_type = str(nested.get("type") or "").strip().lower()
            err_msg = _sanitize_provider_message(
                str(nested.get("message") or "")
            )
        else:
            err_code = str(
                payload.get("err_code") or payload.get("code") or ""
            ).strip().lower()

            err_msg = _sanitize_provider_message(
                str(
                    payload.get("err_msg")
                    or payload.get("message")
                    or payload.get("detail")
                    or ""
                )
            )

    return (
        err_code,
        err_type,
        err_msg or _sanitize_provider_message(response.text),
    )


def _raise_stt_provider_error(
    provider_label: str,
    response: httpx.Response,
) -> None:
    err_code, err_type, err_msg = _extract_provider_error(response)
    lowered = err_msg.lower()

    if (
        response.status_code in (401, 403)
        or err_code in ("invalid_api_key", "incorrect_api_key", "invalid_auth")
        or "invalid api key" in lowered
        or "incorrect api key" in lowered
    ):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"{provider_label} rejected the API key.",
        )

    if (
        response.status_code == 402
        or err_code in (
            "insufficient_quota",
            "billing_not_active",
            "account_deactivated",
        )
        or err_type == "insufficient_quota"
        or "insufficient" in lowered
        or "quota" in lowered
        or "billing" in lowered
        or "credit" in lowered
    ):
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=f"{provider_label} billing or quota limit reached.",
        )

    if response.status_code == 429:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"{provider_label} rate limit exceeded.",
        )

    if response.status_code in (400, 413, 415, 422):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{provider_label} could not process the audio: {err_msg}",
        )

    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=(
            f"{provider_label} failed "
            f"(HTTP {response.status_code}): "
            f"{err_msg or 'Upstream provider error.'}"
        ),
    )


def _parse_stt_json(provider_label: str, response: httpx.Response) -> dict:
    try:
        payload = response.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"{provider_label} returned an invalid response format.",
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"{provider_label} returned an unexpected response payload.",
        )

    return payload


async def _transcribe_whisper_compatible(
    *,
    raw_bytes: bytes,
    filename: str,
    mime_type: str,
    language_code: str | None,
    settings: Settings,
) -> tuple[str, str | None, float | None]:

    base_url = settings.effective_stt_base_url or "https://api.openai.com/v1"
    api_key = settings.effective_stt_api_key

    if not is_stt_configured(settings):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Speech-to-Text provider is not configured. "
                "Set STT_API_KEY (or OPENAI_API_KEY), or point STT_BASE_URL to a local Whisper server in backend/.env."
            ),
        )

    url = f"{base_url.rstrip('/')}/audio/transcriptions"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    model_name = (settings.STT_MODEL or "whisper-1").strip() or "whisper-1"
    response_format = (
        "json" if "transcribe" in model_name.lower() else "verbose_json"
    )

    form_data: dict[str, str] = {
        "model": model_name,
        "response_format": response_format,
    }

    if language_code:
        form_data["language"] = language_code

    client = await get_http_client()

    try:
        response = await client.post(
            url,
            headers=headers,
            files={"file": (filename, raw_bytes, mime_type)},
            data=form_data,
            timeout=float(settings.VOICE_TIMEOUT_SECONDS),
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Speech recognition request timed out.",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach Speech-to-Text provider.",
        ) from exc

    if response.status_code != 200:
        _raise_stt_provider_error("OpenAI Whisper", response)

    payload = _parse_stt_json("OpenAI Whisper", response)

    text = (payload.get("text") or "").strip()
    detected_raw = payload.get("language")
    duration = payload.get("duration")

    detected_name = None

    if detected_raw:
        try:
            detected_name = resolve_language(
                str(detected_raw),
                allow_auto=True,
            ).name
        except HTTPException:
            detected_name = str(detected_raw).title()

    return (
        text,
        detected_name,
        float(duration) if duration is not None else None,
    )


async def _transcribe_deepgram(
    *,
    raw_bytes: bytes,
    mime_type: str,
    language_code: str | None,
    settings: Settings,
) -> tuple[str, str | None, float | None]:

    api_key = settings.effective_stt_api_key

    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Deepgram STT requires STT_API_KEY.",
        )

    params: dict[str, str] = {
        "model": settings.STT_MODEL or "nova-2",
        "smart_format": "true",
    }

    if language_code:
        params["language"] = language_code
    else:
        params["detect_language"] = "true"

    client = await get_http_client()

    try:
        response = await client.post(
            "https://api.deepgram.com/v1/listen",
            headers={
                "Authorization": f"Token {api_key}",
                "Content-Type": mime_type,
            },
            params=params,
            content=raw_bytes,
            timeout=float(settings.VOICE_TIMEOUT_SECONDS),
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Deepgram STT request timed out.",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach Deepgram STT.",
        ) from exc

    if response.status_code != 200:
        _raise_stt_provider_error("Deepgram STT", response)

    data = _parse_stt_json("Deepgram STT", response)

    channels = (data.get("results") or {}).get("channels") or []
    alt = (
        (channels[0].get("alternatives") or [{}])[0]
        if channels
        else {}
    )

    text = (alt.get("transcript") or "").strip()
    detected_code = (
        channels[0].get("detected_language")
        if channels
        else None
    )

    detected_name = None

    if detected_code:
        try:
            detected_name = resolve_language(
                detected_code,
                allow_auto=True,
            ).name
        except HTTPException:
            detected_name = detected_code

    duration = (data.get("metadata") or {}).get("duration")

    return (
        text,
        detected_name,
        float(duration) if duration is not None else None,
    )


async def transcribe_audio_bytes(
    *,
    raw_bytes: bytes,
    content_type: str | None,
    filename: str | None = None,
    language: str = "auto",
    settings: Settings | None = None,
) -> SttResult:

    cfg = settings or get_settings()

    resolved_lang = resolve_language(language, allow_auto=True)

    base_mime, ext = validate_audio_payload(
        raw_bytes,
        content_type,
        cfg,
        filename=filename,
    )

    safe_filename = filename or f"recording{ext}"

    provider = (cfg.STT_PROVIDER or "openai").strip().lower()
    lang_hint = (
        None if resolved_lang.is_auto_detect else resolved_lang.code
    )

    started = time.perf_counter()

    temp_path: Path | None = None

    if cfg.TEMP_AUDIO_DIR and provider != "faster_whisper":
        temp_path = _create_temp_audio_path(ext, cfg)
        temp_path.write_bytes(raw_bytes)

    try:
        if provider == "faster_whisper":
            text, detected_raw, duration = await _transcribe_faster_whisper(
                raw_bytes=raw_bytes,
                ext=ext,
                language_code=lang_hint,
                settings=cfg,
            )

            detected_name = None

            if detected_raw:
                try:
                    detected_name = resolve_language(
                        detected_raw,
                        allow_auto=True,
                    ).name
                except HTTPException:
                    detected_name = detected_raw.title()

        elif provider in ("openai", "whisper_api"):
            text, detected_name, duration = await _transcribe_whisper_compatible(
                raw_bytes=raw_bytes,
                filename=safe_filename,
                mime_type=base_mime,
                language_code=lang_hint,
                settings=cfg,
            )

        elif provider == "deepgram":
            text, detected_name, duration = await _transcribe_deepgram(
                raw_bytes=raw_bytes,
                mime_type=base_mime,
                language_code=lang_hint,
                settings=cfg,
            )

        else:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Unsupported STT_PROVIDER '{provider}'.",
            )

    finally:
        if temp_path and temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                logger.warning("Could not remove temporary audio file.")

    latency_ms = round(
        (time.perf_counter() - started) * 1000,
        2,
    )

    final_language = (
        detected_name
        if resolved_lang.is_auto_detect and detected_name
        else resolved_lang.name
    )

    return SttResult(
        text=text,
        language=final_language,
        detected_language=(
            detected_name if resolved_lang.is_auto_detect else None
        ),
        provider=provider,
        duration_seconds=duration,
        stt_latency_ms=latency_ms,
    )


async def transcribe_upload(
    file: UploadFile,
    *,
    language: str = "auto",
    settings: Settings | None = None,
) -> SttResult:

    cfg = settings or get_settings()
    raw_bytes = await file.read()

    return await transcribe_audio_bytes(
        raw_bytes=raw_bytes,
        content_type=file.content_type,
        filename=file.filename,
        language=language,
        settings=cfg,
    )
