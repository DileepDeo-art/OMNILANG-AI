
import threading
import asyncio
import argostranslate.translate
from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
import time

import httpx
from fastapi import HTTPException, status

from app.config import Settings, get_settings
from app.services.cache_service import (
    build_translation_cache_key,
    cache_service,
)
from app.services.language_service import (
    SupportedLanguage,
    detect_script_language,
    resolve_language,
)
from app.utils.http_client import get_http_client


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

        detected_name = None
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

        try:
            translated_text = await asyncio.to_thread(
                argostranslate.translate.translate,
                text,
                effective_source.code,
                target.code,
            )

        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"Argos translation unavailable for "
                    f"{effective_source.name} to {target.name}. "
                    "Check whether the required language models are installed."
                ),
            ) from exc

        return TranslationResult(
            translated_text=translated_text,
            source_language=effective_source.name,
            target_language=target.name,
            detected_language=detected_name,
            provider=self.name,
        )


class MyMemoryProvider(BaseTranslationProvider):
    name = "mymemory"
    endpoint = "https://api.mymemory.translated.net/get"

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

        params = {
            "q": text,
            "langpair": f"{effective_source.code}|{target.code}",
        }

        if settings.MYMEMORY_EMAIL:
            params["de"] = settings.MYMEMORY_EMAIL

        try:
            client = await get_http_client()

            response = await client.get(
                self.endpoint,
                params=params,
                timeout=float(settings.TRANSLATION_TIMEOUT_SECONDS),
            )

        except httpx.TimeoutException:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Translation provider timed out. Please try again.",
            )

        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach translation provider: {exc}",
            )

        if response.status_code != 200:
            response_body = response.text[:500]
            normalized_body = response_body.lower()

            quota_exhausted = (
                response.status_code == 429
                or "all available free translations" in normalized_body
                or "next available in 24 hours" in normalized_body
                or "quota" in normalized_body
            )

            raise HTTPException(
                status_code=(
                    status.HTTP_429_TOO_MANY_REQUESTS
                    if quota_exhausted
                    else status.HTTP_502_BAD_GATEWAY
                ),
                detail=(
                    f"MyMemory quota exhausted: {response_body}"
                    if quota_exhausted
                    else (
                        f"MyMemory error (HTTP {response.status_code}): "
                        f"{response_body}"
                    )
                ),
            )

        data = response.json()
        response_status = data.get("responseStatus")

        translated = (
            (data.get("responseData") or {})
            .get("translatedText", "")
            .strip()
        )

        if response_status not in (200, "200") or not translated:
            detail_msg = data.get("responseDetails") or "Translation failed."
            normalized_detail = detail_msg.lower()

            quota_exhausted = (
                "all available free translations" in normalized_detail
                or "next available in 24 hours" in normalized_detail
                or "quota" in normalized_detail
            )

            raise HTTPException(
                status_code=(
                    status.HTTP_429_TOO_MANY_REQUESTS
                    if quota_exhausted
                    else status.HTTP_502_BAD_GATEWAY
                ),
                detail=f"Translation provider rejected request: {detail_msg}",
            )

        return TranslationResult(
            translated_text=translated,
            source_language=(
                effective_source.name if source.is_auto_detect else source.name
            ),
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
                detail=(
                    "LibreTranslate provider requires LIBRETRANSLATE_URL "
                    "in backend/.env."
                ),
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

        except httpx.TimeoutException:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="LibreTranslate request timed out.",
            )

        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach LibreTranslate: {exc}",
            )

        

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=(
                    f"LibreTranslate error (HTTP {response.status_code}): "
                    f"{response.text[:200]}"
                ),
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
                detected_name = resolve_language(
                    detected_code,
                    allow_auto=True,
                ).name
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
                detail=(
                    "Google translation provider requires "
                    "GOOGLE_TRANSLATE_API_KEY in backend/.env."
                ),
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

        except httpx.TimeoutException:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Google Translate request timed out.",
            )

        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach Google Translate API: {exc}",
            )

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Google Translate error (HTTP {response.status_code}).",
            )

        translations = (
            response.json().get("data", {}).get("translations") or []
        )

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
                detected_name = resolve_language(
                    detected_code,
                    allow_auto=True,
                ).name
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
                headers={
                    "Authorization": f"DeepL-Auth-Key {settings.DEEPL_API_KEY}"
                },
                data=payload,
                timeout=float(settings.TRANSLATION_TIMEOUT_SECONDS),
            )

        except httpx.TimeoutException:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="DeepL request timed out.",
            )

        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach DeepL API: {exc}",
            )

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

        detected_code = (
            first.get("detected_source_language") or ""
        ).lower()

        detected_name = None

        if detected_code:
            try:
                detected_name = resolve_language(
                    detected_code,
                    allow_auto=True,
                ).name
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

        except httpx.TimeoutException:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="OpenAI translation request timed out.",
            )

        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach OpenAI API: {exc}",
            )

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"OpenAI error (HTTP {response.status_code}).",
            )

        choices = response.json().get("choices") or []

        content = (
            (choices[0].get("message") or {}).get("content", "")
            if choices
            else ""
        )

        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="OpenAI returned an unparseable translation response.",
            )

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


_M2M100_MODEL_NAME = "facebook/m2m100_418M"

_m2m100_tokenizer = None
_m2m100_model = None
_m2m100_lock = threading.Lock()



def _m2m100_translate_sync(
    text: str,
    source_code: str,
    target_code: str,
) -> str:
    global _m2m100_tokenizer, _m2m100_model

    import torch
    import re
    from transformers import (
        M2M100ForConditionalGeneration,
        M2M100Tokenizer,
    )

    with _m2m100_lock:
        if _m2m100_tokenizer is None or _m2m100_model is None:
            _m2m100_tokenizer = M2M100Tokenizer.from_pretrained(
                _M2M100_MODEL_NAME
            )
            _m2m100_model = M2M100ForConditionalGeneration.from_pretrained(
                _M2M100_MODEL_NAME
            )
            _m2m100_model.eval()

        tokenizer = _m2m100_tokenizer
        model = _m2m100_model

        tokenizer.src_lang = source_code

        # Split text into sentences.
        sentences = re.split(r"(?<=[.!?।])\s+", text.strip())

        # Combine sentences into chunks of at most 100 tokens.
        chunks = []
        current_chunk = []

        for sentence in sentences:
            if not sentence.strip():
                continue

            candidate = " ".join(current_chunk + [sentence])

            token_count = len(
                tokenizer(
                    candidate,
                    add_special_tokens=False,
                )["input_ids"]
            )

            if token_count <= 100:
                current_chunk.append(sentence)
                continue

            if current_chunk:
                chunks.append(" ".join(current_chunk))
                current_chunk = []

            # Handle exceptionally long individual sentences.
            words = sentence.split()
            word_group = []

            for word in words:
                candidate_words = word_group + [word]

                count = len(
                    tokenizer(
                        " ".join(candidate_words),
                        add_special_tokens=False,
                    )["input_ids"]
                )

                if count > 100 and word_group:
                    chunks.append(" ".join(word_group))
                    word_group = [word]
                else:
                    word_group = candidate_words

            if word_group:
                current_chunk = [" ".join(word_group)]

        if current_chunk:
            chunks.append(" ".join(current_chunk))
            print(
            "[M2M100 DEBUG] input_chars:",
            len(text),
            "chunk_count:",
            len(chunks),
            "chunk_tokens:",
            [
                len(tokenizer(chunk, add_special_tokens=False)["input_ids"])
                for chunk in chunks
            ],
        )

        translated_chunks = []

        # Translate each chunk separately.
        for chunk in chunks:
            encoded = tokenizer(
                chunk,
                return_tensors="pt",
                truncation=True,
                max_length=512,
            )

            with torch.inference_mode():
                generated = model.generate(
                    **encoded,
                    forced_bos_token_id=tokenizer.get_lang_id(
                        target_code
                    ),
                    max_new_tokens=512,
                    num_beams=4,
                )
                print(
                    "[M2M100 DEBUG] generated_tokens:",
                    generated.shape[1],
                    "last_token:",
                    generated[0, -1].item(),
                    "eos_token:",
                    tokenizer.eos_token_id,
                )

            translated_chunk = tokenizer.batch_decode(
                generated,
                skip_special_tokens=True,
            )[0].strip()

            if translated_chunk:
                translated_chunks.append(translated_chunk)

        return "\n".join(translated_chunks)


class M2M100Provider(BaseTranslationProvider):
    name = "m2m100"

    async def translate(
        self,
        text: str,
        source: SupportedLanguage,
        target: SupportedLanguage,
        settings: Settings,
    ) -> TranslationResult:

        effective_source = source
        detected_name = None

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

        try:
            translated_text = await asyncio.to_thread(
                _m2m100_translate_sync,
                text,
                effective_source.code,
                target.code,
            )

        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="M2M100 translation failed. Check model availability and server resources.",
            ) from exc

        if not translated_text:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="M2M100 returned an empty translation.",
            )

        return TranslationResult(
            translated_text=translated_text,
            source_language=effective_source.name,
            target_language=target.name,
            detected_language=detected_name,
            provider=self.name,
        )



PROVIDERS: dict[str, BaseTranslationProvider] = {
    "mymemory": MyMemoryProvider(),
    "libretranslate": LibreTranslateProvider(),
    "google": GoogleTranslateProvider(),
    "deepl": DeepLProvider(),
    "openai": OpenAIProvider(),
    "argos": ArgosProvider(),
    "m2m100": M2M100Provider(),
}

def _provider_model_version(
    provider_key: str,
    settings: Settings,
) -> str:
    if provider_key == "openai":
        return settings.OPENAI_MODEL or "openai"
    if provider_key == "m2m100":
        return _M2M100_MODEL_NAME

    return "v1"



async def translate_text(
    *,
    text: str,
    source_language: str,
    target_language: str,
    settings: Settings | None = None,
) -> TranslationResult:

    cfg = settings or get_settings()
    clean_text = (text or "").strip()

    if not clean_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Text to translate cannot be empty.",
        )

    source = resolve_language(source_language, allow_auto=True)
    target = resolve_language(target_language, allow_auto=False)

    if not source.is_auto_detect and source.code == target.code:
        return TranslationResult(
            translated_text=clean_text,
            source_language=source.name,
            target_language=target.name,
            detected_language=None,
            provider="passthrough",
            cache_hit=False,
            provider_latency_ms=0.0,
        )

    provider_key = (
        cfg.TRANSLATION_PROVIDER or "mymemory"
    ).strip().lower()

    provider = PROVIDERS.get(provider_key)

    if not provider:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Unsupported TRANSLATION_PROVIDER '{provider_key}'. "
                f"Configure one of: {', '.join(PROVIDERS.keys())}."
            ),
        )

    def make_cache_key(key: str) -> str:
        return build_translation_cache_key(
            text=clean_text,
            source_code=source.code,
            target_code=target.code,
            provider=key,
            model_version=_provider_model_version(key, cfg),
        )

    # Check primary provider cache
    cache_key = make_cache_key(provider_key)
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

    # If MyMemory is primary, also check LibreTranslate cache.
    if provider_key == "mymemory" and cfg.LIBRETRANSLATE_URL:
        libre_cache_key = make_cache_key("libretranslate")
        cached = await cache_service.get_translation(libre_cache_key)

        if cached:
            return TranslationResult(
                translated_text=cached["translated_text"],
                source_language=cached.get("source_language", source.name),
                target_language=cached.get("target_language", target.name),
                detected_language=cached.get("detected_language"),
                provider=cached.get("provider", "libretranslate"),
                cache_hit=True,
                provider_latency_ms=0.0,
            )

    started = time.perf_counter()

    try:
        result = await provider.translate(
            clean_text,
            source,
            target,
            cfg,
        )

    except HTTPException as exc:

        # Fallback only for MyMemory quota exhaustion.
        error_detail = str(exc.detail).lower()

        quota_exhausted = (
            "all available free translations" in error_detail
            or "next available in 24 hours" in error_detail
            or "quota" in error_detail
            or "http 429" in error_detail
        )

        if (
            provider_key != "mymemory"
            or not quota_exhausted
            or not cfg.LIBRETRANSLATE_URL
        ):
            raise

        fallback_provider = PROVIDERS["libretranslate"]

        result = await fallback_provider.translate(
            clean_text,
            source,
            target,
            cfg,
        )

    provider_latency = round(
        (time.perf_counter() - started) * 1000,
        2,
    )

    result.provider_latency_ms = provider_latency
    result.cache_hit = False

    # Save under the provider that actually translated the text.
    actual_cache_key = make_cache_key(result.provider)

    if result.translated_text:
        await cache_service.set_translation(
            actual_cache_key,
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

