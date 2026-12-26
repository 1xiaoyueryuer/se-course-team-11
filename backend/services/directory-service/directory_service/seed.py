"""目录种子：单位与学院（58 条）、咨询主题（12 条）、默认主题—单位关联、工作日历例外与答复时限默认版本。

用法（仓库根目录，需先迁移）::

    uv run --project backend python -m directory_service.seed

数据来源是本目录 ``seeds/units.csv``（课程演示用的模拟部门／学院清单）、``topics.csv``
与 ``calendar_*.csv``（国务院办公厅公布的法定节假日及调休安排）。
按编码幂等：已存在的条目只报告不覆盖，管理端后续的启停用与改名不会被种子回滚。
默认主题—单位关联按 ``(topic_id, unit_id)`` 幂等：缺失时创建为启用，已存在的关联保留管理员设置的启用／停用状态。
工作日历按日期幂等：只补齐缺失的例外项，已存在的日期保留管理员设置的判定与说明。
"""

import argparse
import csv
import sys
from datetime import date
from pathlib import Path

from sqlalchemy import func, select

from directory_service import models
from directory_service.db import get_database

SEEDS_DIR = Path(__file__).resolve().parent.parent / "seeds"
UNITS_CSV = SEEDS_DIR / "units.csv"
TOPICS_CSV = SEEDS_DIR / "topics.csv"
UNIT_KINDS = {"department", "college"}

# 按主题说明与单位职责给出默认可受理单位；学院事务额外关联全部学院。
DEFAULT_TOPIC_UNITS: dict[str, tuple[str, ...]] = {
    "jwsw": ("jwc",),
    "xjzm": ("jwc",),
    "zsgl": ("hqssfw",),
    "stfw": ("hqstfw", "szyyzx"),
    "wlzx": ("szyyzx",),
    "aqgl": ("aqbwb",),
    "hqwx": ("hqwxsd", "hqwyfw"),
    "sfbz": ("jhcwc", "xsc"),
    "jysx": ("xsc",),
    "xyjw": ("zcsysc",),
    "tsgfw": ("tsg",),
    "qt": ("bgs",),
}
ALL_COLLEGE_TOPIC_CODES = {"xyjw"}


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return [row for row in csv.DictReader(handle) if row.get("code")]


def seed_units(session, rows: list[dict]) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    for index, row in enumerate(rows, start=1):
        kind = (row.get("unit_type") or "department").strip()
        if kind not in UNIT_KINDS:
            raise SystemExit(f"单位 {row['code']} 的类型 {kind!r} 不在 {sorted(UNIT_KINDS)} 内")
        existing = session.scalar(
            select(models.Unit).where(models.Unit.code == row["code"].strip().lower())
        )
        if existing is not None:
            results.append((row["code"], f"已存在（{existing.name}）"))
            continue
        sort_order = int(row.get("sort_order") or index)
        session.add(
            models.Unit(
                code=row["code"].strip().lower(),
                name=row["name"].strip(),
                kind=kind,
                description=(row.get("description") or "").strip() or None,
                sort_order=sort_order,
                source="simulation_snapshot",
            )
        )
        session.flush()
        results.append((row["code"], f"已创建（{row['name'].strip()}）"))
    return results


def seed_topics(session, rows: list[dict]) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    for index, row in enumerate(rows, start=1):
        existing = session.scalar(
            select(models.Topic).where(models.Topic.code == row["code"].strip().lower())
        )
        if existing is not None:
            results.append((row["code"], f"已存在（{existing.name}）"))
            continue
        session.add(
            models.Topic(
                code=row["code"].strip().lower(),
                name=row["name"].strip(),
                description=(row.get("description") or "").strip() or None,
                sort_order=int(row.get("sort_order") or index),
            )
        )
        session.flush()
        results.append((row["code"], f"已创建（{row['name'].strip()}）"))
    return results


def seed_topic_units(session) -> list[tuple[str, str]]:
    """幂等预置默认主题—单位关联；已有关系不覆盖管理员设置的启用状态。"""

    topics = {topic.code: topic for topic in session.scalars(select(models.Topic))}
    units = {unit.code: unit for unit in session.scalars(select(models.Unit))}
    pairs: list[tuple[str, str]] = []
    for topic_code, unit_codes in DEFAULT_TOPIC_UNITS.items():
        pairs.extend((topic_code, unit_code) for unit_code in unit_codes)
        if topic_code in ALL_COLLEGE_TOPIC_CODES:
            pairs.extend(
                (topic_code, unit_code)
                for unit_code, unit in sorted(units.items())
                if unit.kind == "college"
            )
    seen: set[tuple[str, str]] = set()
    results: list[tuple[str, str]] = []
    for topic_code, unit_code in pairs:
        if (topic_code, unit_code) in seen:
            continue
        seen.add((topic_code, unit_code))
        topic = topics.get(topic_code)
        unit = units.get(unit_code)
        label = f"{topic_code}→{unit_code}"
        if topic is None or unit is None:
            missing = topic_code if topic is None else unit_code
            raise SystemExit(f"默认主题—单位关联引用了不存在的编码：{missing}")
        existing = session.scalar(
            select(models.TopicUnit).where(
                models.TopicUnit.topic_id == topic.id,
                models.TopicUnit.unit_id == unit.id,
            )
        )
        if existing is not None:
            state = "启用" if existing.is_active else "停用"
            results.append((label, f"已存在（{state}，保留现状）"))
            continue
        session.add(models.TopicUnit(topic_id=topic.id, unit_id=unit.id, is_active=True))
        session.flush()
        results.append((label, "已创建（启用）"))
    return results


def load_calendar_rows() -> list[dict]:
    """读取全部年度节假日 CSV；日期唯一，布尔值与说明需合法。"""

    rows: list[dict] = []
    seen: dict[date, str] = {}
    for path in sorted(SEEDS_DIR.glob("calendar_*.csv")):
        with path.open(encoding="utf-8", newline="") as handle:
            for line_no, row in enumerate(csv.DictReader(handle), start=2):
                raw_date = (row.get("date") or "").strip()
                if not raw_date:
                    continue
                try:
                    day = date.fromisoformat(raw_date)
                except ValueError as exc:
                    raise SystemExit(f"{path.name} 第 {line_no} 行日期无效：{raw_date!r}") from exc
                if day in seen:
                    raise SystemExit(f"节假日日期重复：{day.isoformat()}（{seen[day]} 与 {path.name}）")
                seen[day] = path.name
                raw_flag = (row.get("is_workday") or "").strip().lower()
                if raw_flag not in {"true", "false"}:
                    raise SystemExit(
                        f"{path.name} 第 {line_no} 行 is_workday 须为 true／false：{raw_flag!r}"
                    )
                note = (row.get("note") or "").strip()
                if len(note) > 200:
                    raise SystemExit(f"{path.name} 第 {line_no} 行说明超过 200 字")
                rows.append(
                    {"date": day, "is_workday": raw_flag == "true", "note": note or None}
                )
    return rows


def seed_calendar(session) -> list[tuple[str, str]]:
    """幂等预置法定节假日与调休；已存在的日期不覆盖管理员设置的判定和说明。"""

    rows = load_calendar_rows()
    if not rows:
        return []
    dates = [row["date"] for row in rows]
    existing = {
        rule.date: rule
        for rule in session.scalars(
            select(models.CalendarRule).where(models.CalendarRule.date.in_(dates))
        )
    }
    results: list[tuple[str, str]] = []
    for row in rows:
        day = row["date"]
        label = day.isoformat()
        rule = existing.get(day)
        if rule is not None:
            state = "工作日" if rule.is_workday else "休息"
            results.append((label, f"已存在（{state}，保留现状）"))
            continue
        session.add(
            models.CalendarRule(
                date=day,
                is_workday=row["is_workday"],
                note=row["note"],
            )
        )
        session.flush()
        results.append((label, "已创建（工作日）" if row["is_workday"] else "已创建（休息）"))
    return results


def ensure_deadline(session) -> str:
    count = session.scalar(select(func.count()).select_from(models.DeadlineSetting)) or 0
    if count:
        return f"已有 {count} 个版本，保留现有设置"
    session.add(
        models.DeadlineSetting(version=1, workdays=3, note="默认答复时限：3 个工作日")
    )
    session.flush()
    return "已创建版本 1（3 个工作日）"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="预置目录基础数据")
    parser.add_argument("--quiet", action="store_true", help="只打印汇总")
    args = parser.parse_args(argv)

    units = load_rows(UNITS_CSV)
    topics = load_rows(TOPICS_CSV)
    database = get_database()
    with database.session_scope() as session:
        unit_results = seed_units(session, units)
        topic_results = seed_topics(session, topics)
        topic_unit_results = seed_topic_units(session)
        calendar_results = seed_calendar(session)
        deadline_result = ensure_deadline(session)
    if not args.quiet:
        for code, result in unit_results + topic_results + topic_unit_results + calendar_results:
            print(f"{code}\t{result}")
    created_links = sum(1 for _, result in topic_unit_results if result.startswith("已创建"))
    created_calendar = sum(1 for _, result in calendar_results if result.startswith("已创建"))
    print(
        f"单位：共 {len(unit_results)} 条；主题：共 {len(topic_results)} 条；"
        f"默认主题—单位关联：共 {len(topic_unit_results)} 条（新增 {created_links}，"
        f"已存在 {len(topic_unit_results) - created_links}）；"
        f"工作日历例外：共 {len(calendar_results)} 条（新增 {created_calendar}，"
        f"已存在 {len(calendar_results) - created_calendar}）；时限设置：{deadline_result}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
