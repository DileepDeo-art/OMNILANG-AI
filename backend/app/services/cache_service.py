from collections import OrderedDict
import hashlib
import json
import logging
import threading
import time
from typing import Any

import redis.asyncio as redis_async

from app.config import Settings, get_settings

logger = logging.getLogger("omnilang.cache")


def normalize_cache_text(text: str) -> str:
    # Preserve line boundaries while collapsing extra inline spaces so multiline formatting isn't merged
    lines = [" ".join(line.split()) for line in (text or "").strip().splitlines()]
    return "\n".join(lines).strip()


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
        self._lock = threading.Lock()
        self._memory_cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self._hits: int = 0
        self._misses: int = 0

    @property
    def is_enabled(self) -> bool:
        """True only when Redis is connected."""
        return self._enabled and self._client is not None

    @property
    def is_memory_enabled(self) -> bool:
        """Bounded LRU in-memory fallback is always available."""
        return True

    async def init(self, settings: Settings | None = None) -> None:
        cfg = settings or get_settings()

        if not cfg.REDIS_URL:
            self._client = None
            self._enabled = False
            logger.info("Redis URL not configured; using bounded in-memory translation cache.")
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
            logger.info("Redis translation cache connected.")
        except Exception as exc:
            logger.warning(
                "Redis unavailable; using bounded in-memory translation cache: %s",
                exc,
            )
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

    def clear_memory_cache(self) -> None:
        with self._lock:
            self._memory_cache.clear()
            self._hits = 0
            self._misses = 0

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "redis_enabled": self.is_enabled,
                "memory_entries": len(self._memory_cache),
                "hits": self._hits,
                "misses": self._misses,
            }

    def _get_memory(self, cache_key: str) -> dict[str, Any] | None:
        now = time.monotonic()
        with self._lock:
            entry = self._memory_cache.get(cache_key)
            if entry is None:
                return None

            expires_at, payload = entry
            if now >= expires_at:
                self._memory_cache.pop(cache_key, None)
                return None

            self._memory_cache.move_to_end(cache_key)
            return payload

    def _set_memory(
        self,
        cache_key: str,
        payload: dict[str, Any],
        ttl_seconds: int,
    ) -> None:
        max_entries = max(
            50, int(get_settings().TRANSLATION_MEMORY_CACHE_MAX_ENTRIES or 1000)
        )
        now = time.monotonic()

        with self._lock:
            expired_keys = [
                key
                for key, (expires_at, _) in self._memory_cache.items()
                if now >= expires_at
            ]
            for key in expired_keys:
                self._memory_cache.pop(key, None)

            if cache_key in self._memory_cache:
                self._memory_cache.move_to_end(cache_key)
            self._memory_cache[cache_key] = (now + ttl_seconds, payload)

            while len(self._memory_cache) > max_entries:
                self._memory_cache.popitem(last=False)

    async def get_translation(self, cache_key: str) -> dict[str, Any] | None:
        if self.is_enabled:
            try:
                raw = await self._client.get(cache_key)
                if raw:
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict) and parsed.get("translated_text"):
                        self._set_memory(
                            cache_key,
                            parsed,
                            get_settings().TRANSLATION_CACHE_TTL_SECONDS,
                        )
                        with self._lock:
                            self._hits += 1
                        return parsed
            except Exception as exc:
                logger.debug("Redis cache read skipped: %s", exc)

        hit = self._get_memory(cache_key)
        with self._lock:
            if hit is not None:
                self._hits += 1
            else:
                self._misses += 1
        return hit

    async def set_translation(
        self,
        cache_key: str,
        payload: dict[str, Any],
        ttl_seconds: int,
    ) -> bool:
        if not payload.get("translated_text") or ttl_seconds <= 0:
            return False

        self._set_memory(cache_key, payload, ttl_seconds)

        if self.is_enabled:
            try:
                serialized = json.dumps(payload, ensure_ascii=False)
                await self._client.set(cache_key, serialized, ex=ttl_seconds)
            except Exception as exc:
                logger.debug("Redis cache write skipped: %s", exc)

        return True


cache_service = TranslationCacheService()
