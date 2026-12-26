"""进程内指标注册表：输出 Prometheus 文本格式，不依赖额外中间件。"""

import os
import threading
import time
from collections import defaultdict
from collections.abc import Callable

DURATION_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(**labels: str) -> str:
    return "{" + ",".join(f'{key}="{_escape(str(value))}"' for key, value in labels.items()) + "}"


def _read_rss_bytes() -> float | None:
    """读取 Linux 进程 RSS；其他平台返回 None，不伪造数值。"""

    try:
        with open("/proc/self/statm", encoding="utf-8") as handle:
            pages = int(handle.read().split()[1])
        return float(pages * os.sysconf("SC_PAGE_SIZE"))
    except (OSError, ValueError, IndexError, AttributeError):
        return None


class MetricsRegistry:
    """线程安全的最小 HTTP／运行时／业务指标注册表。"""

    def __init__(self, service_name: str) -> None:
        self.service_name = service_name
        self._lock = threading.Lock()
        self._started_at = time.time()
        self._requests: dict[tuple[str, str, str], int] = defaultdict(int)
        self._durations: dict[tuple[str, str, str], dict] = {}
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._custom_counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._collectors: list[Callable[["MetricsRegistry"], None]] = []
        self._collectors.append(self._collect_runtime)

    def add_collector(self, collector: Callable[["MetricsRegistry"], None]) -> None:
        self._collectors.append(collector)

    def observe_request(
        self, *, method: str, route: str, status_code: int, duration_seconds: float
    ) -> None:
        status = str(status_code)
        key = (method.upper(), route or "unmatched", status)
        with self._lock:
            self._requests[key] += 1
            bucket = self._durations.setdefault(
                key, {"count": 0, "sum": 0.0, "buckets": [0] * len(DURATION_BUCKETS)}
            )
            bucket["count"] += 1
            bucket["sum"] += duration_seconds
            for index, limit in enumerate(DURATION_BUCKETS):
                if duration_seconds <= limit:
                    bucket["buckets"][index] += 1

    def set_gauge(self, name: str, *, labels: dict[str, str], value: float) -> None:
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            self._gauges[key] = float(value)

    def inc_counter(
        self, name: str, *, labels: dict[str, str] | None = None, amount: float = 1.0
    ) -> None:
        key = (name, tuple(sorted((labels or {}).items())))
        with self._lock:
            self._custom_counters[key] = self._custom_counters.get(key, 0.0) + amount

    def _collect_runtime(self, registry: "MetricsRegistry") -> None:
        registry.set_gauge(
            "se_course_process_uptime_seconds",
            labels={},
            value=time.time() - self._started_at,
        )
        registry.set_gauge(
            "se_course_process_threads", labels={}, value=float(threading.active_count())
        )
        rss = _read_rss_bytes()
        if rss is not None:
            registry.set_gauge("se_course_process_resident_memory_bytes", labels={}, value=rss)

    def _collect(self) -> None:
        for collector in list(self._collectors):
            try:
                collector(self)
            except Exception:  # noqa: BLE001 - 单个采集器失败不影响指标输出
                continue

    def render_prometheus(self) -> str:
        self._collect()
        lines: list[str] = []
        with self._lock:
            lines.extend(
                [
                    "# HELP se_course_http_requests_total Total HTTP requests handled.",
                    "# TYPE se_course_http_requests_total counter",
                ]
            )
            for (method, route, status), count in sorted(self._requests.items()):
                labels = _labels(
                    service=self.service_name, method=method, route=route, status=status
                )
                lines.append(f"se_course_http_requests_total{labels} {count}")

            lines.extend(
                [
                    "# HELP se_course_http_request_duration_seconds HTTP request latency.",
                    "# TYPE se_course_http_request_duration_seconds histogram",
                ]
            )
            for (method, route, status), bucket in sorted(self._durations.items()):
                base = {
                    "service": self.service_name,
                    "method": method,
                    "route": route,
                    "status": status,
                }
                cumulative = 0
                for limit, count in zip(DURATION_BUCKETS, bucket["buckets"]):
                    cumulative += count
                    labels = _labels(**base, le=f"{limit:g}")
                    lines.append(
                        f"se_course_http_request_duration_seconds_bucket{labels} {cumulative}"
                    )
                labels = _labels(**base, le="+Inf")
                lines.append(
                    f"se_course_http_request_duration_seconds_bucket{labels} {bucket['count']}"
                )
                label_text = _labels(**base)
                lines.append(
                    f"se_course_http_request_duration_seconds_sum{label_text} {bucket['sum']:.6f}"
                )
                lines.append(
                    f"se_course_http_request_duration_seconds_count{label_text} {bucket['count']}"
                )

            if self._gauges:
                lines.extend(
                    [
                        "# HELP se_course_gauge Runtime gauge exposed by the application.",
                        "# TYPE se_course_gauge gauge",
                    ]
                )
                for (name, label_items), value in sorted(self._gauges.items()):
                    labels = _labels(service=self.service_name, **dict(label_items))
                    lines.append(f"{name}{labels} {value:g}")

            if self._custom_counters:
                for (name, label_items), value in sorted(self._custom_counters.items()):
                    labels = _labels(service=self.service_name, **dict(label_items))
                    lines.append(f"{name}{labels} {value:g}")
        return "\n".join(lines) + "\n"


class RequestTimer:
    """请求耗时计时器。"""

    def __init__(self) -> None:
        self.started = time.perf_counter()

    def elapsed(self) -> float:
        return time.perf_counter() - self.started
