import asyncio
from dataclasses import dataclass
import time

import edge_tts
from fastapi import HTTPException, status
import httpx

from app.config import Settings, get_settings
from app.services.language_service import resolve_language
from app.utils.http_client import get_http_client

EDGE_VOICES_BY_LANGUAGE: dict[str, list[dict[str, str]]] = {
    "English": [
        {"id": "en-US-AriaNeural", "name": "Aria (US)", "gender": "Female"},
        {"id": "en-US-GuyNeural", "name": "Guy (US)", "gender": "Male"},
        {"id": "en-GB-SoniaNeural", "name": "Sonia (UK)", "gender": "Female"},
    ],
    "Hindi": [
        {"id": "hi-IN-SwaraNeural", "name": "Swara", "gender": "Female"},
        {"id": "hi-IN-MadhurNeural", "name": "Madhur", "gender": "Male"},
    ],
    "Spanish": [
        {"id": "es-ES-ElviraNeural", "name": "Elvira (ES)", "gender": "Female"},
        {"id": "es-ES-AlvaroNeural", "name": "Alvaro (ES)", "gender": "Male"},
    ],
    "French": [
        {"id": "fr-FR-DeniseNeural", "name": "Denise", "gender": "Female"},
        {"id": "fr-FR-HenriNeural", "name": "Henri", "gender": "Male"},
    ],
    "German": [
        {"id": "de-DE-KatjaNeural", "name": "Katja", "gender": "Female"},
        {"id": "de-DE-ConradNeural", "name": "Conrad", "gender": "Male"},
    ],
    "Japanese": [
        {"id": "ja-JP-NanamiNeural", "name": "Nanami", "gender": "Female"},
        {"id": "ja-JP-KeitaNeural", "name": "Keita", "gender": "Male"},
    ],
    "Chinese": [
        {"id": "zh-CN-XiaoxiaoNeural", "name": "Xiaoxiao", "gender": "Female"},
        {"id": "zh-CN-YunxiNeural", "name": "Yunxi", "gender": "Male"},
    ],
    "Arabic": [
        {"id": "ar-SA-ZariyahNeural", "name": "Zariyah", "gender": "Female"},
        {"id": "ar-SA-HamedNeural", "name": "Hamed", "gender": "Male"},
    ],
    "Portuguese": [
        {"id": "pt-BR-FranciscaNeural", "name": "Francisca", "gender": "Female"},
        {"id": "pt-BR-AntonioNeural", "name": "Antonio", "gender": "Male"},
    ],
    "Korean": [
        {"id": "ko-KR-SunHiNeural", "name": "SunHi", "gender": "Female"},
        {"id": "ko-KR-InJoonNeural", "name": "InJoon", "gender": "Male"},
    ],
    "Italian": [
        {"id": "it-IT-ElsaNeural", "name": "Elsa", "gender": "Female"},
        {"id": "it-IT-DiegoNeural", "name": "Diego", "gender": "Male"},
    ],
    "Russian": [
        {"id": "ru-RU-SvetlanaNeural", "name": "Svetlana", "gender": "Female"},
        {"id": "ru-RU-DmitryNeural", "name": "Dmitry", "gender": "Male"},
    ],
}

OPENAI_VOICES = [
    {"id": "alloy", "name": "Alloy", "gender": "Neutral"},
    {"id": "nova", "name": "Nova", "gender": "Female"},
    {"id": "echo", "name": "Echo", "gender": "Male"},
    {"id": "shimmer", "name": "Shimmer", "gender": "Female"},
    {"id": "onyx", "name": "Onyx", "gender": "Male"},
    {"id": "fable", "name": "Fable", "gender": "Neutral"},
]


@dataclass
class TtsResult:
    audio_bytes: bytes
    mime_type: str
    voice_id: str
    language: str
    provider: str
    tts_latency_ms: float


def is_tts_configured(settings: Settings | None = None) -> bool:
    cfg = settings or get_settings()
    provider = (cfg.TTS_PROVIDER or "edge").strip().lower()
    if provider == "edge":
        return True
    if provider in ("openai", "elevenlabs"):
        return bool(cfg.effective_tts_api_key)
    return False


def get_available_voices(settings: Settings | None = None) -> list[dict[str, str]]:
    cfg = settings or get_settings()
    provider = (cfg.TTS_PROVIDER or "edge").strip().lower()
    items: list[dict[str, str]] = []

    if provider == "openai":
        for lang_name in EDGE_VOICES_BY_LANGUAGE:
            lang = resolve_language(lang_name, allow_auto=False)
            for voice in OPENAI_VOICES:
                items.append(
                    {
                        "id": voice["id"],
                        "name": voice["name"],
                        "gender": voice["gender"],
                        "language": lang.name,
                        "language_code": lang.code,
                        "provider": "openai",
                    }
                )
        return items

    for lang_name, voices in EDGE_VOICES_BY_LANGUAGE.items():
        lang = resolve_language(lang_name, allow_auto=False)
        for voice in voices:
            items.append(
                {
                    "id": voice["id"],
                    "name": voice["name"],
                    "gender": voice["gender"],
                    "language": lang.name,
                    "language_code": lang.code,
                    "provider": provider,
                }
            )
    return items


def _resolve_voice_id(
    language_name: str, requested_voice: str | None, provider: str
) -> str:
    if provider == "openai":
        valid_ids = {v["id"] for v in OPENAI_VOICES}
        if requested_voice and requested_voice in valid_ids:
            return requested_voice
        return "alloy"

    lang_voices = EDGE_VOICES_BY_LANGUAGE.get(language_name) or EDGE_VOICES_BY_LANGUAGE["English"]
    if requested_voice:
        for v in lang_voices:
            if v["id"] == requested_voice:
                return v["id"]
    return lang_voices[0]["id"]


async def _synthesize_edge_tts(
    *,
    text: str,
    voice_id: str,
    timeout_seconds: int,
) -> bytes:
    async def _collect() -> bytes:
        communicate = edge_tts.Communicate(text, voice_id)
        chunks = bytearray()
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                chunks.extend(chunk["data"])
        return bytes(chunks)

    try:
        audio_bytes = await asyncio.wait_for(
            _collect(), timeout=float(timeout_seconds)
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Edge TTS synthesis timed out.",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Edge TTS synthesis failed: {exc}",
        )

    if not audio_bytes:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Edge TTS returned empty audio.",
        )
    return audio_bytes


async def _synthesize_openai_tts(
    *,
    text: str,
    voice_id: str,
    settings: Settings,
) -> bytes:
    api_key = settings.effective_tts_api_key
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OpenAI TTS requires TTS_API_KEY (or OPENAI_API_KEY) in backend/.env.",
        )

    base_url = settings.effective_tts_base_url or "https://api.openai.com/v1"
    client = await get_http_client()
    try:
        response = await client.post(
            f"{base_url.rstrip('/')}/audio/speech",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.TTS_MODEL or "tts-1",
                "input": text,
                "voice": voice_id,
                "response_format": "mp3",
            },
            timeout=float(settings.VOICE_TIMEOUT_SECONDS),
        )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="OpenAI TTS request timed out.",
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not reach OpenAI TTS: {exc}",
        )

    if response.status_code != 200 or not response.content:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"OpenAI TTS failed (HTTP {response.status_code}).",
        )
    return response.content


async def _synthesize_elevenlabs_tts(
    *,
    text: str,
    voice_id: str,
    settings: Settings,
) -> bytes:
    api_key = settings.effective_tts_api_key
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ElevenLabs TTS requires TTS_API_KEY in backend/.env.",
        )

    target_voice = voice_id if not voice_id.endswith("Neural") else "21m00Tcm4TlvDq8ikWAM"
    client = await get_http_client()
    try:
        response = await client.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{target_voice}",
            headers={
                "xi-api-key": api_key,
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
            },
            json={
                "text": text,
                "model_id": settings.TTS_MODEL or "eleven_multilingual_v2",
            },
            timeout=float(settings.VOICE_TIMEOUT_SECONDS),
        )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="ElevenLabs TTS request timed out.",
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not reach ElevenLabs TTS: {exc}",
        )

    if response.status_code != 200 or not response.content:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"ElevenLabs TTS failed (HTTP {response.status_code}).",
        )
    return response.content


async def synthesize_speech(
    *,
    text: str,
    language: str = "English",
    voice: str | None = None,
    settings: Settings | None = None,
) -> TtsResult:
    cfg = settings or get_settings()
    clean_text = (text or "").strip()
    if not clean_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Cannot synthesize speech from empty text.",
        )

    resolved_lang = resolve_language(language, allow_auto=False)
    provider = (cfg.TTS_PROVIDER or "edge").strip().lower()
    voice_id = _resolve_voice_id(resolved_lang.name, voice, provider)

    started = time.perf_counter()
    if provider == "edge":
        audio_bytes = await _synthesize_edge_tts(
            text=clean_text,
            voice_id=voice_id,
            timeout_seconds=cfg.VOICE_TIMEOUT_SECONDS,
        )
    elif provider == "openai":
        audio_bytes = await _synthesize_openai_tts(
            text=clean_text,
            voice_id=voice_id,
            settings=cfg,
        )
    elif provider == "elevenlabs":
        audio_bytes = await _synthesize_elevenlabs_tts(
            text=clean_text,
            voice_id=voice_id,
            settings=cfg,
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Unsupported TTS_PROVIDER '{provider}'. Use 'edge', 'openai', or 'elevenlabs'.",
        )

    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    return TtsResult(
        audio_bytes=audio_bytes,
        mime_type="audio/mpeg",
        voice_id=voice_id,
        language=resolved_lang.name,
        provider=provider,
        tts_latency_ms=latency_ms,
    )
