from collections import defaultdict, deque
import threading
import time

from fastapi import Depends, HTTPException, status

from app.config import get_settings
from app.models.user import User
from app.utils.dependencies import get_current_user

_buckets: dict[int, deque[float]] = defaultdict(deque)
_rate_lock = threading.Lock()


def check_voice_rate_limit(
    current_user: User = Depends(get_current_user),
) -> User:
    settings = get_settings()
    limit = max(1, settings.VOICE_RATE_LIMIT_PER_MINUTE)
    now = time.monotonic()
    window_start = now - 60.0

    with _rate_lock:
        bucket = _buckets[current_user.id]
        while bucket and bucket[0] < window_start:
            bucket.popleft()

        if len(bucket) >= limit:
            retry_after = max(1, int(60 - (now - bucket[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Voice rate limit exceeded ({limit} requests/min). Retry in {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)

        # Periodically prune inactive user buckets so memory stays bounded
        if len(_buckets) > 1000:
            stale_ids = [
                uid
                for uid, dq in _buckets.items()
                if not dq or dq[-1] < window_start
            ]
            for uid in stale_ids:
                _buckets.pop(uid, None)

    return current_user


def reset_rate_limits() -> None:
    with _rate_lock:
        _buckets.clear()
