"""网关上游健康监控与状态变化告警。"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

AlertCallback = Callable[[dict], Awaitable[None]]
StateCallback = Callable[[str, bool], None]


class UpstreamMonitor:
    """周期性探测上游；连续失败达到阈值或恢复时只告警一次。"""

    def __init__(
        self,
        *,
        probe: Callable[[], dict[str, str]],
        on_state: StateCallback | None = None,
        on_alert: AlertCallback | None = None,
        failure_threshold: int = 2,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("连续失败阈值至少为 1")
        self._probe = probe
        self._on_state = on_state
        self._on_alert = on_alert
        self._failure_threshold = failure_threshold
        self._consecutive_failures: dict[str, int] = defaultdict(int)
        self._alerted: set[str] = set()

    async def _emit(self, upstream: str, status: str, detail: str) -> None:
        payload = {
            "service": "gateway",
            "upstream": upstream,
            "status": status,
            "detail": detail,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
        }
        if status == "unhealthy":
            logger.error("上游 %s 健康检查连续失败：%s", upstream, detail)
        else:
            logger.info("上游 %s 已恢复健康", upstream)
        if self._on_alert is not None:
            try:
                await self._on_alert(payload)
            except Exception:  # noqa: BLE001 - 告警投递失败不能影响监控循环
                logger.exception("上游告警通知发送失败：%s", upstream)

    async def check_once(self) -> dict[str, str]:
        statuses = await asyncio.to_thread(self._probe)
        for upstream, detail in statuses.items():
            healthy = detail == "ok"
            if self._on_state is not None:
                self._on_state(upstream, healthy)
            if healthy:
                self._consecutive_failures[upstream] = 0
                if upstream in self._alerted:
                    self._alerted.remove(upstream)
                    await self._emit(upstream, "recovered", "healthz ok")
                continue
            self._consecutive_failures[upstream] += 1
            if (
                self._consecutive_failures[upstream] >= self._failure_threshold
                and upstream not in self._alerted
            ):
                self._alerted.add(upstream)
                await self._emit(upstream, "unhealthy", detail)
        return statuses

    async def run(self, interval_seconds: float) -> None:
        while True:
            try:
                await self.check_once()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - 监控循环不能因单次异常退出
                logger.exception("上游健康监控周期执行失败")
            await asyncio.sleep(interval_seconds)
