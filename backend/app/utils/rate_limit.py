from collections import defaultdict, deque
import time

from fastapi import Depends, HTTPException, status

from app.config import get_settings
from app.models.user import User
from app.utils.dependencies import get_current_user

_buckets: dict[int, deque[float]] = defaultdict(deque)


def check_voice_rate_limit(
    current_user: User = Depends(get_current_user),
) -> User:
    settings = get_settings()
    limit = max(1, settings.VOICE_RATE_LIMIT_PER_MINUTE)
    now = time.monotonic()
    window_start = now - 60.0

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
    return current_user


def reset_rate_limits() -> None:
    _buckets.clear()
