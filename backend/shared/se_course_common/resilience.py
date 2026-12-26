"""客户端负载均衡与熔断器（课程规模轻量实现）。

服务发现采用“编排提供的端点列表”：单个环境变量可用逗号分隔多个上游地址
（如 ``http://identity:8001,http://identity2:8001``），客户端按轮询选择健康端点并在
连续失败后熔断，冷却后进入半开探测。
"""

import threading
import time
from collections import deque
from collections.abc import Callable


def parse_base_urls(value: str) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in value.split(","):
        url = raw.strip().rstrip("/")
        if url and url not in seen:
            seen.add(url)
            result.append(url)
    if not result:
        raise ValueError("至少需要一个上游服务地址")
    return tuple(result)


class CircuitBreaker:
    """三态熔断器：closed → open（失败阈值）→ half_open（冷却后探测）→ closed/open。"""

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        recovery_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1 or recovery_seconds < 0:
            raise ValueError("熔断参数不合法")
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._state = "closed"
        self._failures = 0
        self._opened_at = 0.0
        self._probe_in_flight = False

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    def allow(self) -> bool:
        with self._lock:
            if self._state == "closed":
                return True
            if self._state == "open":
                if self._clock() - self._opened_at >= self.recovery_seconds:
                    self._state = "half_open"
                    self._probe_in_flight = True
                    return True
                return False
            # half_open：只放行一个探测请求。
            if self._probe_in_flight:
                return False
            self._probe_in_flight = True
            return True

    def record_success(self) -> None:
        with self._lock:
            self._state = "closed"
            self._failures = 0
            self._probe_in_flight = False

    def record_failure(self) -> None:
        with self._lock:
            if self._state == "half_open":
                self._state = "open"
                self._opened_at = self._clock()
                self._probe_in_flight = False
                return
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._state = "open"
                self._opened_at = self._clock()
                self._failures = 0
            self._probe_in_flight = False


class EndpointPool:
    """把一组上游地址封装为轮询负载均衡池。"""

    def __init__(
        self,
        urls: tuple[str, ...],
        *,
        failure_threshold: int = 5,
        recovery_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not urls:
            raise ValueError("至少需要一个上游端点")
        self.urls = tuple(urls)
        self._breakers = {
            url: CircuitBreaker(
                failure_threshold=failure_threshold,
                recovery_seconds=recovery_seconds,
                clock=clock,
            )
            for url in self.urls
        }
        self._lock = threading.Lock()
        self._order = deque(self.urls)

    def next(self) -> tuple[str, CircuitBreaker] | None:
        """按轮询顺序返回第一个允许请求的端点；全部熔断时返回 None。"""

        with self._lock:
            count = len(self.urls)
            for _ in range(count):
                url = self._order[0]
                self._order.rotate(-1)
                breaker = self._breakers[url]
                if breaker.allow():
                    return url, breaker
            return None
