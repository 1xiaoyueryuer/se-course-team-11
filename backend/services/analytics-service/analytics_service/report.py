"""FR-17：提交、办结、评价按各自发生时间独立筛选。"""

from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from typing import get_args

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from analytics_service.db import projection, supervision_projection
from analytics_service.projection import Status

BEIJING = timezone(timedelta(hours=8))


def _percentage(count: int, total: int) -> float | None:
    return round(count * 100 / total, 2) if total else None


def _ratings(scores: Counter[int]) -> dict:
    return {
        "count": scores.total(),
        "distribution": [scores[score] for score in range(1, 6)],
    }


def _groups(counts: Counter[int], names: dict[int, str]) -> list[dict]:
    return [
        {"id": key, "name": names[key], "count": counts[key]}
        for key in sorted(counts, key=lambda key: (-counts[key], key))
    ]


def _trend(daily: Counter[date], start: date, end: date) -> dict:
    """短区间逐日补零，跨多个学期时合并为月或年。"""
    days = (end - start).days + 1
    if days <= 92:
        step = "day"
        buckets = {(start + timedelta(days=i)).isoformat(): 0 for i in range(days)}
    elif days <= 3 * 366:
        step = "month"
        buckets = {
            f"{month // 12:04d}-{month % 12 + 1:02d}": 0
            for month in range(start.year * 12 + start.month - 1, end.year * 12 + end.month)
        }
    else:
        step = "year"
        buckets = {f"{year:04d}": 0 for year in range(start.year, end.year + 1)}
    length = {"day": 10, "month": 7, "year": 4}[step]
    for day, count in daily.items():
        buckets[day.isoformat()[:length]] += count
    return {
        "interval": step,
        "items": [{"period": label, "count": count} for label, count in buckets.items()],
    }


def build_report(session: Session, start: date, end: date) -> dict:
    since = datetime.combine(start, time.min, BEIJING)
    until = datetime.combine(end, time.max, BEIJING)
    columns = projection.c
    statement = select(projection).where(
        or_(
            columns.created_at.between(since, until),
            columns.closed_at.between(since, until),
            columns.initial_at.between(since, until),
            columns.follow_up_at.between(since, until),
        )
    ).order_by(columns.created_at, columns.id)

    statuses = dict.fromkeys(get_args(Status), 0)
    daily: Counter[date] = Counter()
    units: Counter[int] = Counter()
    topics: Counter[int] = Counter()
    unit_names: dict[int, str] = {}
    topic_names: dict[int, str] = {}
    initial: Counter[int] = Counter()
    follow_up: Counter[int] = Counter()
    closed = on_time = missing_deadline = 0
    duration = timedelta()

    for row in session.execute(statement):
        if since <= row.created_at <= until:
            statuses[row.status] += 1
            daily[row.created_at.astimezone(BEIJING).date()] += 1
            units[row.unit_id] += 1
            unit_names[row.unit_id] = row.unit_name
            topics[row.topic_id] += 1
            topic_names[row.topic_id] = row.topic_name

        if row.status == "closed" and row.closed_at and since <= row.closed_at <= until:
            closed += 1
            duration += row.closed_at - row.created_at
            if row.first_reply_due is None or row.first_reply_at is None:
                missing_deadline += 1
            elif row.first_reply_at.astimezone(BEIJING).date() <= row.first_reply_due:
                on_time += 1

        if row.initial_at and since <= row.initial_at <= until:
            initial[row.initial_rating] += 1
        if row.follow_up_at and since <= row.follow_up_at <= until:
            follow_up[row.follow_up_rating] += 1

    score_sum = sum(score * count for score, count in initial.items())
    satisfied = sum(count for score, count in initial.items() if score >= 3)
    supervision_count, overdue_count = session.execute(
        select(
            func.count(),
            func.count(func.distinct(supervision_projection.c.consultation_id)),
        ).where(supervision_projection.c.created_at.between(since, until))
    ).one()
    return {
        "from": start,
        "to": end,
        "no_data": not (daily or closed or initial or follow_up),
        "total": daily.total(),
        "statuses": statuses,
        "by_unit": _groups(units, unit_names),
        "by_topic": _groups(topics, topic_names),
        "trend": _trend(daily, start, end),
        "closed": closed,
        "on_time": on_time,
        "missing_deadline": missing_deadline,
        "on_time_rate": _percentage(on_time, closed) if closed > missing_deadline else None,
        "average_hours": round(duration.total_seconds() / 3600 / closed, 2) if closed else None,
        "ratings": {
            **_ratings(initial),
            "average": round(score_sum / initial.total(), 2) if initial else None,
            "satisfaction_rate": _percentage(satisfied, initial.total()),
        },
        "follow_ups": _ratings(follow_up),
        # 督办次数按督办记录创建时间统计；超时单量按咨询去重。
        "supervision": {
            "status": "ready",
            "overdue_count": overdue_count,
            "supervision_count": supervision_count,
        },
    }
