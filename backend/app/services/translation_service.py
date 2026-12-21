from abc import ABC, abstractmethod
import asyncio
from collections import OrderedDict
from dataclasses import dataclass
import json
import logging
import time

from fastapi import HTTPException, status
import httpx

from app.config import Settings, get_settings
from app.services.cache_service import build_translation_cache_key, cache_service
from app.services.language_service import (
    SupportedLanguage,
    detect_script_language,
    resolve_language,
)
from app.services.model_manager import model_manager
from app.utils.http_client import get_http_client

logger = logging.getLogger("omnilang.translation")

_MAX_INFLIGHT_LOCKS = 512


@dataclass
class TranslationResult:
    translated_text: str
    source_language: str
    target_language: str
    detected_language: str | None
    provider: str
    cache_hit: bool = False
    provider_latency_ms: float | None = None


class BaseTranslationProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def translate(
        self,
        text: str,
        source: SupportedLanguage,
        target: SupportedLanguage,
        settings: Settings,
    ) -> TranslationResult:
        raise NotImplementedError


class ArgosProvider(BaseTranslationProvider):
    name = "argos"

    async def translate(
        self,
        text: str,
        source: SupportedLanguage,
        target: SupportedLanguage,
        settings: Settings,
    ) -> TranslationResult:
        detected_name: str | None = None
        effective_source = source

        if source.is_auto_detect:
            effective_source = detect_script_language(text)
            detected_name = effective_source.name

        if effective_source.code == target.code:
            return TranslationResult(
                translated_text=text,
                source_language=effective_source.name,
                target_language=target.name,
                detected_language=detected_name,
                provider=self.name,
            )

        translated_text, route = await asyncio.to_thread(
            model_manager.translate_sync,
            text=text,
            source_code=effective_source.code,
            target_code=target.code,
            settings=settings,
        )

        if not (translated_text or "").strip():
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Argos translation returned an empty response.",
            )

        logger.debug(
            "Argos translation complete: %s->%s via %s",
            effective_source.code,
            target.code,
            route.mode,
        )

        return TranslationResult(
            translated_text=translated_text,
            source_language=effective_source.name,
            target_language=target.name,
            detected_language=detected_name,
            provider=self.name,
        )


class LibreTranslateProvider(BaseTranslationProvider):
    name = "libretranslate"

    async def translate(
        self,
        text: str,
        source: SupportedLanguage,
        target: SupportedLanguage,
        settings: Settings,
    ) -> TranslationResult:
        if not settings.LIBRETRANSLATE_URL:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="LibreTranslate provider requires LIBRETRANSLATE_URL in backend/.env.",
            )

        url = f"{settings.LIBRETRANSLATE_URL.rstrip('/')}/translate"
        payload: dict[str, str] = {
            "q": text,
            "source": "auto" if source.is_auto_detect else source.code,
            "target": target.code,
            "format": "text",
        }
        if settings.LIBRETRANSLATE_API_KEY:
            payload["api_key"] = settings.LIBRETRANSLATE_API_KEY

        try:
            client = await get_http_client()
            response = await client.post(
                url,
                json=payload,
                timeout=float(settings.TRANSLATION_TIMEOUT_SECONDS),
            )
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="LibreTranslate request timed out.",
            ) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach LibreTranslate: {exc}",
            ) from exc

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"LibreTranslate error (HTTP {response.status_code}).",
            )

        data = response.json()
        translated = (data.get("translatedText") or "").strip()
        if not translated:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="LibreTranslate returned an empty translation.",
            )

        detected_info = data.get("detectedLanguage") or {}
        detected_code = detected_info.get("language")
        detected_name = None
        if detected_code:
            try:
                detected_name = resolve_language(detected_code, allow_auto=True).name
            except HTTPException:
                detected_name = detected_code

        return TranslationResult(
            translated_text=translated,
            source_language=detected_name or source.name,
            target_language=target.name,
            detected_language=detected_name,
            provider=self.name,
        )


class GoogleTranslateProvider(BaseTranslationProvider):
    name = "google"
    endpoint = "https://translation.googleapis.com/language/translate/v2"

    async def translate(
        self,
        text: str,
        source: SupportedLanguage,
        target: SupportedLanguage,
        settings: Settings,
    ) -> TranslationResult:
        if not settings.GOOGLE_TRANSLATE_API_KEY:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Google translation provider requires GOOGLE_TRANSLATE_API_KEY in backend/.env.",
            )

        payload: dict[str, str] = {
            "q": text,
            "target": target.code,
            "format": "text",
        }
        if not source.is_auto_detect:
            payload["source"] = source.code

        try:
            client = await get_http_client()
            response = await client.post(
                self.endpoint,
                params={"key": settings.GOOGLE_TRANSLATE_API_KEY},
                json=payload,
                timeout=float(settings.TRANSLATION_TIMEOUT_SECONDS),
            )
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Google Translate request timed out.",
            ) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach Google Translate API: {exc}",
            ) from exc

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Google Translate error (HTTP {response.status_code}).",
            )

        translations = response.json().get("data", {}).get("translations") or []
        if not translations:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Google Translate returned no translation entries.",
            )

        first = translations[0]
        translated = (first.get("translatedText") or "").strip()
        detected_code = first.get("detectedSourceLanguage")
        detected_name = None
        if detected_code:
            try:
                detected_name = resolve_language(detected_code, allow_auto=True).name
            except HTTPException:
                detected_name = detected_code

        return TranslationResult(
            translated_text=translated,
            source_language=detected_name or source.name,
            target_language=target.name,
            detected_language=detected_name,
            provider=self.name,
        )


class DeepLProvider(BaseTranslationProvider):
    name = "deepl"

    async def translate(
        self,
        text: str,
        source: SupportedLanguage,
        target: SupportedLanguage,
        settings: Settings,
    ) -> TranslationResult:
        if not settings.DEEPL_API_KEY:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="DeepL provider requires DEEPL_API_KEY in backend/.env.",
            )

        payload: dict[str, str] = {
            "text": text,
            "target_lang": target.code.upper(),
        }
        if not source.is_auto_detect:
            payload["source_lang"] = source.code.upper()

        try:
            client = await get_http_client()
            response = await client.post(
                settings.DEEPL_API_URL,
                headers={"Authorization": f"DeepL-Auth-Key {settings.DEEPL_API_KEY}"},
                data=payload,
                timeout=float(settings.TRANSLATION_TIMEOUT_SECONDS),
            )
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="DeepL request timed out.",
            ) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach DeepL API: {exc}",
            ) from exc

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"DeepL error (HTTP {response.status_code}).",
            )

        translations = response.json().get("translations") or []
        if not translations:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="DeepL returned no translation entries.",
            )

        first = translations[0]
        translated = (first.get("text") or "").strip()
        detected_code = (first.get("detected_source_language") or "").lower()
        detected_name = None
        if detected_code:
            try:
                detected_name = resolve_language(detected_code, allow_auto=True).name
            except HTTPException:
                detected_name = detected_code

        return TranslationResult(
            translated_text=translated,
            source_language=detected_name or source.name,
            target_language=target.name,
            detected_language=detected_name,
            provider=self.name,
        )


class OpenAIProvider(BaseTranslationProvider):
    name = "openai"

    async def translate(
        self,
        text: str,
        source: SupportedLanguage,
        target: SupportedLanguage,
        settings: Settings,
    ) -> TranslationResult:
        if not settings.OPENAI_API_KEY:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="OpenAI provider requires OPENAI_API_KEY in backend/.env.",
            )

        source_desc = (
            "auto-detected language"
            if source.is_auto_detect
            else f"{source.name} ({source.code})"
        )
        system_prompt = (
            "You are a precise multilingual translator. "
            "Respond ONLY with valid JSON containing keys "
            '"translated_text" and "detected_language" (English language name).'
        )
        user_prompt = (
            f"Translate the following text from {source_desc} "
            f"to {target.name} ({target.code}):\n\n{text}"
        )

        url = f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions"
        try:
            client = await get_http_client()
            response = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": settings.OPENAI_MODEL,
                    "temperature": 0.1,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=float(settings.TRANSLATION_TIMEOUT_SECONDS),
            )
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="OpenAI translation request timed out.",
            ) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach OpenAI API: {exc}",
            ) from exc

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"OpenAI error (HTTP {response.status_code}).",
            )

        choices = response.json().get("choices") or []
        content = (choices[0].get("message") or {}).get("content", "") if choices else ""
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="OpenAI returned an unparseable translation response.",
            ) from exc

        translated = (parsed.get("translated_text") or "").strip()
        detected = parsed.get("detected_language")
        if not translated:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="OpenAI returned an empty translation.",
            )

        return TranslationResult(
            translated_text=translated,
            source_language=detected or source.name,
            target_language=target.name,
            detected_language=detected if source.is_auto_detect else None,
            provider=self.name,
        )


PROVIDERS: dict[str, BaseTranslationProvider] = {
    "argos": ArgosProvider(),
    "libretranslate": LibreTranslateProvider(),
    "google": GoogleTranslateProvider(),
    "deepl": DeepLProvider(),
    "openai": OpenAIProvider(),
}

_inflight_locks: OrderedDict[str, asyncio.Lock] = OrderedDict()


def _get_inflight_lock(cache_key: str) -> asyncio.Lock:
    lock = _inflight_locks.get(cache_key)
    if lock is not None:
        _inflight_locks.move_to_end(cache_key)
        return lock
    lock = asyncio.Lock()
    _inflight_locks[cache_key] = lock
    if len(_inflight_locks) > _MAX_INFLIGHT_LOCKS:
        oldest_key, oldest_lock = _inflight_locks.popitem(last=False)
        if oldest_lock.locked():
            _inflight_locks[oldest_key] = oldest_lock
    return lock


def _provider_model_version(provider_key: str, settings: Settings) -> str:
    if provider_key == "openai":
        return settings.OPENAI_MODEL or "openai"
    if provider_key == "argos":
        return "argos-v1"
    return "v1"


async def translate_text(
    *,
    text: str,
    source_language: str,
    target_language: str,
    settings: Settings | None = None,
) -> TranslationResult:
    cfg = settings or get_settings()

    # Preserve internal newlines & indentation while trimming outer blank margins
    normalized_input = (text or "").strip("\r\n ")
    if not normalized_input or not normalized_input.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Text to translate cannot be empty.",
        )

    if len(normalized_input) > cfg.MAX_TRANSLATION_CHARS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Input exceeds maximum allowed length of {cfg.MAX_TRANSLATION_CHARS} characters.",
        )

    source = resolve_language(source_language, allow_auto=True)
    target = resolve_language(target_language, allow_auto=False)

    if not source.is_auto_detect and source.code == target.code:
        return TranslationResult(
            translated_text=normalized_input,
            source_language=source.name,
            target_language=target.name,
            detected_language=None,
            provider="passthrough",
            cache_hit=False,
            provider_latency_ms=0.0,
        )

    provider_key = (cfg.TRANSLATION_PROVIDER or "argos").strip().lower()
    provider = PROVIDERS.get(provider_key)
    if not provider:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Unsupported TRANSLATION_PROVIDER '{provider_key}'. "
                f"Configure one of: {', '.join(PROVIDERS.keys())}."
            ),
        )

    effective_source_code = source.code
    resolved_auto_source: SupportedLanguage | None = None
    if source.is_auto_detect and provider_key == "argos":
        resolved_auto_source = detect_script_language(normalized_input)
        effective_source_code = f"auto:{resolved_auto_source.code}"

    cache_key = build_translation_cache_key(
        text=normalized_input,
        source_code=effective_source_code,
        target_code=target.code,
        provider=provider_key,
        model_version=_provider_model_version(provider_key, cfg),
    )

    cached = await cache_service.get_translation(cache_key)
    if cached:
        return TranslationResult(
            translated_text=cached["translated_text"],
            source_language=cached.get("source_language", source.name),
            target_language=cached.get("target_language", target.name),
            detected_language=cached.get("detected_language"),
            provider=cached.get("provider", provider_key),
            cache_hit=True,
            provider_latency_ms=0.0,
        )

    async with _get_inflight_lock(cache_key):
        # Double-check cache after acquiring single-flight lock
        cached_after = await cache_service.get_translation(cache_key)
        if cached_after:
            return TranslationResult(
                translated_text=cached_after["translated_text"],
                source_language=cached_after.get("source_language", source.name),
                target_language=cached_after.get("target_language", target.name),
                detected_language=cached_after.get("detected_language"),
                provider=cached_after.get("provider", provider_key),
                cache_hit=True,
                provider_latency_ms=0.0,
            )

        started = time.perf_counter()
        try:
            if resolved_auto_source is not None and provider_key == "argos":
                # Avoid running language detection twice while preserving detected_language output
                if resolved_auto_source.code == target.code:
                    result = TranslationResult(
                        translated_text=normalized_input,
                        source_language=resolved_auto_source.name,
                        target_language=target.name,
                        detected_language=resolved_auto_source.name,
                        provider=provider.name,
                    )
                else:
                    translated_text, _route = await asyncio.wait_for(
                        asyncio.to_thread(
                            model_manager.translate_sync,
                            text=normalized_input,
                            source_code=resolved_auto_source.code,
                            target_code=target.code,
                            settings=cfg,
                        ),
                        timeout=float(max(5, cfg.TRANSLATION_TIMEOUT_SECONDS)),
                    )
                    if not (translated_text or "").strip():
                        raise HTTPException(
                            status_code=status.HTTP_502_BAD_GATEWAY,
                            detail="Argos translation returned an empty response.",
                        )
                    result = TranslationResult(
                        translated_text=translated_text,
                        source_language=resolved_auto_source.name,
                        target_language=target.name,
                        detected_language=resolved_auto_source.name,
                        provider=provider.name,
                    )
            else:
                result = await asyncio.wait_for(
                    provider.translate(normalized_input, source, target, cfg),
                    timeout=float(max(5, cfg.TRANSLATION_TIMEOUT_SECONDS)),
                )
        except asyncio.TimeoutError as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=f"Translation request timed out after {cfg.TRANSLATION_TIMEOUT_SECONDS}s.",
            ) from exc

        provider_latency = round((time.perf_counter() - started) * 1000, 2)
        result.provider_latency_ms = provider_latency
        result.cache_hit = False

        if result.translated_text:
            await cache_service.set_translation(
                cache_key,
                {
                    "translated_text": result.translated_text,
                    "source_language": result.source_language,
                    "target_language": result.target_language,
                    "detected_language": result.detected_language,
                    "provider": result.provider,
                },
                ttl_seconds=cfg.TRANSLATION_CACHE_TTL_SECONDS,
            )

        return result
