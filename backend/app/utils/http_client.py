import httpx

from app.config import get_settings

_http_client: httpx.AsyncClient | None = None


def _build_client() -> httpx.AsyncClient:
    settings = get_settings()
    limits = httpx.Limits(
        max_connections=settings.HTTP_MAX_CONNECTIONS,
        max_keepalive_connections=settings.HTTP_MAX_KEEPALIVE_CONNECTIONS,
        keepalive_expiry=30.0,
    )
    timeout = httpx.Timeout(
        timeout=float(settings.TRANSLATION_TIMEOUT_SECONDS),
        connect=5.0,
    )
    return httpx.AsyncClient(
        limits=limits,
        timeout=timeout,
        http2=False,
    )


async def init_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = _build_client()
    return _http_client


async def close_http_client() -> None:
    global _http_client
    if _http_client is not None and not _http_client.is_closed:
        await _http_client.aclose()
    _http_client = None


async def get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = _build_client()
    return _http_client
