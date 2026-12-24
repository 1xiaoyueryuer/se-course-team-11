"""F05 阶段时限计算的纯规则测试（不连数据库、不启动服务）。"""

from datetime import date, timedelta

from consultation_service.service import compute_stage_due
from notification_service.worker import _retry_delay


class FakeDirectory:
    def __init__(self, *, version: int = 7, workdays: int = 3, holidays=()):
        self.version = version
        self.workdays = workdays
        self.holidays = set(holidays)

    def get_json(self, path: str, *, params: dict | None = None):
        if path == "/internal/deadline-settings":
            return {"current": {"version": self.version, "workdays": self.workdays}}
        if path == "/internal/calendar":
            start = date.fromisoformat(params["start"])
            end = date.fromisoformat(params["end"])
            days = []
            current = start
            while current <= end:
                days.append(
                    {
                        "date": current.isoformat(),
                        "is_workday": current.weekday() < 5
                        and current not in self.holidays,
                    }
                )
                current += timedelta(days=1)
            return {"days": days}
        raise AssertionError(f"未预期的目录接口：{path}")


def test_stage_due_skips_weekend_and_holiday_and_returns_rule_version() -> None:
    directory = FakeDirectory(
        version=7,
        workdays=3,
        holidays={date(2026, 3, 10)},
    )
    # 2026-03-06 是周五：下一个工作日 3/9、3/10（假期跳过）、3/11、3/12。
    due_at, rule_version = compute_stage_due(directory, start=date(2026, 3, 6))
    assert due_at == date(2026, 3, 12)
    assert rule_version == 7


def test_stage_due_uses_configured_workdays() -> None:
    directory = FakeDirectory(version=2, workdays=1)
    due_at, rule_version = compute_stage_due(directory, start=date(2026, 3, 6))
    assert due_at == date(2026, 3, 9)
    assert rule_version == 2


def test_retry_delay_is_exponential_and_capped() -> None:
    assert _retry_delay(1, 30) == 30
    assert _retry_delay(2, 30) == 60
    assert _retry_delay(3, 30) == 120
    assert _retry_delay(20, 30) == 3600
