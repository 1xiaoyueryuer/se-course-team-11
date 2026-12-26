"""FR-17：真实网关、咨询服务、统计服务与独立测试库。"""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from analytics_service.db import projection, supervision_projection
from analytics_service.projection import refresh_projection
from conftest import INTERNAL_TOKEN, Platform, ensure_topic_unit
from se_course_common.errors import AppError, ErrorCode
from test_consultation_api import get, login, post, submitted_id

REPORT = "/api/v1/analytics/report"
SOURCE = "/internal/analytics/projection"
SUPERVISION_SOURCE = "/internal/analytics/supervisions"


@pytest.fixture(scope="module")
def admin(platform: Platform) -> str:
    return login(platform, platform.seed_admin, platform.seed_admin_password)


def test_report_permissions_and_empty_range(platform: Platform, admin: str) -> None:
    path = f"{REPORT}?from=2001-01-01&to=2001-01-02"
    assert httpx.get(platform.gateway_url + path).status_code == 401
    for username in ("student01", "staff01"):
        assert get(platform, login(platform, username), path).status_code == 403
    assert get(platform, admin, REPORT + "?from=2026-01-02&to=2026-01-01").status_code == 400
    assert get(platform, admin, REPORT + "?from=bad&to=2026-01-01").status_code == 422
    assert get(platform, admin, "/api/v1/analytics/export").status_code == 404
    assert get(platform, admin, SOURCE).status_code == 404
    assert httpx.get(platform.url("consultation") + SOURCE).status_code == 401
    result = get(platform, admin, path)
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["no_data"] and body["total"] == 0
    assert body["on_time_rate"] is None and body["average_hours"] is None
    assert body["ratings"]["average"] is None and body["ratings"]["satisfaction_rate"] is None
    assert body["supervision"] == {
        "status": "ready", "overdue_count": 0, "supervision_count": 0
    }


def test_report_tracks_real_changes(platform: Platform, admin: str) -> None:
    student = login(platform, "student01")
    staff = login(platform, "staff01")
    unit = get(platform, staff, "/api/v1/auth/me").json()["unit_id"]
    topic = get(platform, admin, "/api/v1/topics").json()["items"][0]["id"]
    ensure_topic_unit(platform, admin, topic_id=topic, unit_id=unit)
    today = datetime.now(timezone(timedelta(hours=8))).date()
    path = f"{REPORT}?from={today}&to={today + timedelta(days=1)}"
    before = get(platform, admin, path).json()
    cid = submitted_id(platform, student, {"unit_a": unit, "topic": topic})
    base = f"/api/v1/consultations/{cid}"
    pending = get(platform, admin, path).json()
    assert pending["statuses"]["pending"] == before["statuses"]["pending"] + 1
    assert post(platform, staff, base + "/claim").is_success
    assert post(platform, staff, base + "/progress", {"content": "已派人跟进"}).is_success
    assert post(platform, staff, base + "/final-reply", {"content": "维修完成"}).is_success
    rating = {"rating": 3, "comment": "统计投影不应包含的文字", "is_public": False}
    assert post(platform, student, base + "/evaluations", rating).is_success
    assert post(platform, student, base + "/evaluations/follow-up", {"rating": 1}).is_success

    after = get(platform, admin, path).json()
    assert get(platform, admin, path).json() == after
    assert after["total"] == before["total"] + 1
    assert after["closed"] == before["closed"] + 1
    # 认领→进展（计入首次回复）→办结均在时限内：应计为按期，而不是缺失时限。
    assert after["on_time"] == before["on_time"] + 1
    assert after["missing_deadline"] == before["missing_deadline"]
    assert after["ratings"]["distribution"][2] == before["ratings"]["distribution"][2] + 1
    assert after["follow_ups"]["distribution"][0] == before["follow_ups"]["distribution"][0] + 1
    assert rating["comment"] not in str(after)
    source = httpx.get(
        platform.url("consultation") + SOURCE,
        headers={"X-Internal-Token": INTERNAL_TOKEN},
        params={"page_size": 100},
    ).json()
    fact = next(row for row in source["items"] if row["id"] == cid)
    assert set(fact) == set(projection.c.keys())
    assert fact["first_reply_at"] < fact["closed_at"]
    assert fact["initial_rating"] == 3 and fact["follow_up_rating"] == 1


def test_multiple_pages_and_beijing_dates(platform: Platform, admin: str) -> None:
    """在测试库生成固定跨日样本，覆盖第 101 条、零日、跨期办结和两档初评。"""
    engine = sa.create_engine(platform.role_url("consultation"))
    with engine.begin() as db:
        ids = db.scalars(sa.text("""
            INSERT INTO consultations
                (type, topic_id, topic_name, unit_id, unit_name, student_id, content,
                 public_content, status, created_at, closed_at, first_reply_at, stage_due_at)
            SELECT 'repair', 7, '维修', 10, '测试单位', 99, '测试内容', '',
                   CASE n WHEN 1 THEN 'closed' WHEN 2 THEN 'closed'
                          WHEN 3 THEN 'supervising' WHEN 4 THEN 'processing'
                          WHEN 5 THEN 'cancelled' ELSE 'pending' END,
                   CASE n WHEN 1 THEN '2020-01-01 15:00Z'::timestamptz
                          WHEN 101 THEN '2020-01-04 15:59:59.999999Z'::timestamptz
                          ELSE '2020-01-01 16:00Z'::timestamptz END,
                   CASE WHEN n <= 2 THEN '2020-01-02 17:00Z'::timestamptz END,
                   CASE WHEN n <= 2 THEN '2020-01-02 17:00Z'::timestamptz END,
                   DATE '2020-01-02'
            FROM generate_series(1, 101) AS n RETURNING id
        """)).all()
        db.execute(sa.text("""
            INSERT INTO timeline_events (consultation_id, event_type, created_at)
            VALUES (:id, 'progress', '2020-01-02 15:59Z'), (:id, 'progress', '2020-01-02 16:01Z')
        """), {"id": ids[0]})
        db.execute(sa.text("""
            INSERT INTO evaluations (consultation_id, kind, student_id, rating, created_at)
            VALUES (:a, 'initial', 99, 5, '2020-01-02 18:00Z'),
                   (:b, 'initial', 99, 2, '2020-01-02 19:00Z'),
                   (:b, 'follow_up', 99, 4, '2020-01-04 16:00Z')
        """), {"a": ids[0], "b": ids[1]})
    try:
        path = REPORT + "?from=2020-01-02&to=2020-01-04"
        result = get(platform, admin, path)
        assert result.status_code == 200, result.text
        body = result.json()
        assert body["total"] == 100
        assert body["statuses"] == {
            "pending": 96, "processing": 1, "closed": 1, "supervising": 1, "cancelled": 1
        }
        assert [row["count"] for row in body["trend"]["items"]] == [99, 0, 1]
        assert body["by_unit"] == [{"id": 10, "name": "测试单位", "count": 100}]
        assert body["by_topic"] == [{"id": 7, "name": "维修", "count": 100}]
        assert body["closed"] == 2 and body["on_time_rate"] == 50
        assert body["average_hours"] == 25.5
        assert body["ratings"]["average"] == 3.5
        assert body["ratings"]["satisfaction_rate"] == 50
        assert body["follow_ups"]["count"] == 0
        later = get(platform, admin, REPORT + "?from=2020-01-05&to=2020-01-05").json()
        assert later["total"] == 0 and not later["no_data"]
        assert later["follow_ups"]["distribution"] == [0, 0, 0, 1, 0]
    finally:
        with engine.begin() as db:
            db.execute(sa.text("DELETE FROM consultations WHERE id = ANY(:ids)"), {"ids": ids})
        engine.dispose()


def test_supervision_history_counts(platform: Platform, admin: str) -> None:
    """督办历史次数来自独立投影；按创建时间筛选，超时单量按咨询去重。"""
    engine = sa.create_engine(platform.role_url("consultation"))
    consultation_ids: list[int] = []
    with engine.begin() as db:
        for index, at in ((1, "2021-05-03 01:00Z"), (2, "2021-05-03 02:00Z")):
            consultation_ids.append(
                db.scalar(
                    sa.text("""
                        INSERT INTO consultations
                            (type, topic_id, topic_name, unit_id, unit_name, student_id,
                             content, public_content, status, created_at, stage_due_at)
                        VALUES ('repair', 7, '维修', 10, '测试单位', 99, :content, '',
                                'supervising', CAST(:at AS timestamptz), DATE '2021-05-03')
                        RETURNING id
                    """),
                    {"content": f"督办统计测试 {index}", "at": at},
                )
            )
        first, second = consultation_ids
        db.execute(
            sa.text("""
                INSERT INTO supervisions
                    (consultation_id, trigger_type, rule_version, stage_no, due_at,
                     status, dedup_key, created_at, resolved_at)
                VALUES
                    (:first, 'timeout', 1, 1, DATE '2021-05-03', 'resolved',
                     'analytics-test-a-1', '2021-05-03 10:00Z', '2021-05-04 01:00Z'),
                    (:first, 'timeout', 1, 2, DATE '2021-05-04', 'open',
                     'analytics-test-a-2', '2021-05-04 10:00Z', NULL),
                    (:second, 'timeout', 1, 1, DATE '2021-05-04', 'open',
                     'analytics-test-b-1', '2021-05-04 09:00Z', NULL),
                    (:first, 'timeout', 1, 3, DATE '2021-05-06', 'open',
                     'analytics-test-a-3', '2021-05-06 10:00Z', NULL)
            """),
            {"first": first, "second": second},
        )
    try:
        result = get(platform, admin, REPORT + "?from=2021-05-03&to=2021-05-04")
        assert result.status_code == 200, result.text
        assert result.json()["supervision"] == {
            "status": "ready",
            "overdue_count": 2,
            "supervision_count": 3,
        }
        first_day = get(platform, admin, REPORT + "?from=2021-05-03&to=2021-05-03").json()
        assert first_day["supervision"] == {
            "status": "ready", "overdue_count": 1, "supervision_count": 1
        }
        later = get(platform, admin, REPORT + "?from=2021-05-06&to=2021-05-06").json()
        assert later["supervision"] == {
            "status": "ready", "overdue_count": 1, "supervision_count": 1
        }
        empty_day = get(platform, admin, REPORT + "?from=2021-05-05&to=2021-05-05").json()
        assert empty_day["supervision"] == {
            "status": "ready", "overdue_count": 0, "supervision_count": 0
        }

        source = httpx.get(
            platform.url("consultation") + SUPERVISION_SOURCE,
            headers={"X-Internal-Token": INTERNAL_TOKEN},
            params={"page_size": 100},
        )
        assert source.status_code == 200, source.text
        facts = [row for row in source.json()["items"] if row["consultation_id"] in consultation_ids]
        assert len(facts) == 4
        assert set(facts[0]) == set(supervision_projection.c.keys())

        analytics_engine = sa.create_engine(platform.role_url("analytics"))
        with Session(analytics_engine) as session:
            projected = session.execute(
                sa.select(supervision_projection).where(
                    supervision_projection.c.consultation_id.in_(consultation_ids)
                )
            ).all()
            assert len(projected) == 4
        analytics_engine.dispose()
    finally:
        with engine.begin() as db:
            db.execute(
                sa.text("DELETE FROM consultations WHERE id = ANY(:ids)"),
                {"ids": consultation_ids},
            )
        engine.dispose()


def test_incomplete_page_rolls_back(platform: Platform, admin: str) -> None:
    assert get(platform, admin, REPORT + "?from=2020-01-01&to=2020-01-02").is_success
    engine = sa.create_engine(platform.role_url("analytics"))
    upstream = Mock()
    upstream.get_json.return_value = {"page": 1, "page_size": 100, "total": 1, "items": []}
    query = sa.select(projection).order_by(projection.c.id)
    with Session(engine) as session:
        before = session.execute(query).all()
        with pytest.raises(AppError) as exc:
            refresh_projection(session, upstream)
        session.rollback()
        assert exc.value.code == ErrorCode.SERVICE_UNAVAILABLE
        assert session.execute(query).all() == before
    engine.dispose()
