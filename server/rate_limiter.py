from collections import defaultdict, deque
import math
import threading
import time
from typing import Deque, Dict, Tuple

from fastapi import HTTPException, Request


class SlidingWindowRateLimiter:
    """מגביל קצב בקשות (Sliding Window) בזיכרון עבור נקודות קצה רגישות."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, bucket: str, client_ip: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        key = (bucket, client_ip)

        with self._lock:
            timestamps = self._hits[key]
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= self.max_requests:
                retry_after = max(1, math.ceil(self.window_seconds - (now - timestamps[0])))
                raise HTTPException(
                    status_code=429,
                    detail="בוצעו יותר מדי ניסיונות בזמן קצר. נא להמתין ולנסות שוב.",
                    headers={"Retry-After": str(retry_after)},
                )

            timestamps.append(now)


def rate_limit_dependency(limiter: SlidingWindowRateLimiter, bucket: str):
    """תלות FastAPI המגבילה בקשות לפי כתובת ה-IP הישירה של הלקוח."""

    def _enforce(request: Request) -> None:
        # שימוש ב-request.client.host ישירות (ולא בכותרות הניתנות לזיוף)
        client_ip = request.client.host if request.client else "unknown"
        limiter.check(bucket, client_ip)

    return _enforce
