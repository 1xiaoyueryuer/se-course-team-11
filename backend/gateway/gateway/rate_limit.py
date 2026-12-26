"""网关进程内滑动窗口限流。

课程演示不引入 Redis 等额外中间件，限流状态保存在当前网关进程；多副本部署时每个网关
实例独立计数，生产可替换为共享计数器。窗口与阈值由环境变量配置，0 表示关闭该类限流。
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable


class SlidingWindowLimiter:
    def __init__(
        self,
        *,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if window_seconds <= 0:
            raise ValueError("限流窗口必须大于 0")
        self.window_seconds = window_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str, limit: int) -> tuple[bool, int]:
        """记录一次命中；超限时返回 ``(False, 建议重试秒数)``。"""

        if limit <= 0:
            return True, 0
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= limit:
                retry_after = max(1, math.ceil(hits[0] + self.window_seconds - now))
                return False, retry_after
            hits.append(now)
        return True, 0
