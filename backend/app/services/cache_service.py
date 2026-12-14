import hashlib
import json
import logging
from typing import Any

import redis.asyncio as redis_async

from app.config import Settings, get_settings

logger = logging.getLogger("omnilang.cache")


def normalize_cache_text(text: str) -> str:
    return " ".join((text or "").strip().split())


def build_translation_cache_key(
    *,
    text: str,
    source_code: str,
    target_code: str,
    provider: str,
    model_version: str = "v1",
) -> str:
    normalized = normalize_cache_text(text)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return (
        f"omnilang:tr:v1:{provider.lower()}:{model_version}:"
        f"{source_code.lower()}:{target_code.lower()}:{digest}"
    )


class TranslationCacheService:
    def __init__(self) -> None:
        self._client: Any = None
        self._enabled: bool = False

    @property
    def is_enabled(self) -> bool:
        return self._enabled and self._client is not None

    async def init(self, settings: Settings | None = None) -> None:
        cfg = settings or get_settings()
        if not cfg.REDIS_URL:
            self._client = None
            self._enabled = False
            return

        try:
            client = redis_async.from_url(
                cfg.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=cfg.REDIS_SOCKET_TIMEOUT_SECONDS,
                socket_timeout=cfg.REDIS_SOCKET_TIMEOUT_SECONDS,
            )
            await client.ping()
            self._client = client
            self._enabled = True
        except Exception as exc:
            logger.warning("Redis unavailable; continuing without Redis cache: %s", exc)
            self._client = None
            self._enabled = False

    def set_client_for_testing(self, client: Any) -> None:
        self._client = client
        self._enabled = client is not None

    async def close(self) -> None:
        if self._client is not None:
            close_fn = getattr(self._client, "aclose", None) or getattr(
                self._client, "close", None
            )
            if close_fn:
                try:
                    result = close_fn()
                    if hasattr(result, "__await__"):
                        await result
                except Exception:
                    pass
        self._client = None
        self._enabled = False

    async def get_translation(self, cache_key: str) -> dict[str, Any] | None:
        if not self.is_enabled:
            return None
        try:
            raw = await self._client.get(cache_key)
            if not raw:
                return None
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get("translated_text"):
                return parsed
            return None
        except Exception as exc:
            logger.debug("Redis cache read skipped: %s", exc)
            return None

    async def set_translation(
        self,
        cache_key: str,
        payload: dict[str, Any],
        ttl_seconds: int,
    ) -> bool:
        if not self.is_enabled:
            return False
        if not payload.get("translated_text") or ttl_seconds <= 0:
            return False
        try:
            serialized = json.dumps(payload, ensure_ascii=False)
            await self._client.set(cache_key, serialized, ex=ttl_seconds)
            return True
        except Exception as exc:
            logger.debug("Redis cache write skipped: %s", exc)
            return False


cache_service = TranslationCacheService()
