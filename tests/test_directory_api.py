"""F02 基础数据与目录：真实进程＋真实 PostgreSQL 的接口、权限与规则测试。

覆盖需求 FR-03／FR-04（主题与单位目录、工作日与答复时限）、BR-01／BR-29（管理动作留痕、
停用不删除）与场景 SC-02／SC-15（服务间只走内部接口）。请求经网关（浏览器路径），
内部接口走服务直连。
"""

import uuid
from datetime import date, timedelta

import httpx
import pytest
import sqlalchemy as sa

from conftest import Platform

INTERNAL = {"X-Internal-Token": "integration-test-internal-token"}
JSON = {"Content-Type": "application/json"}


def login(platform: Platform, username: str, password: str) -> str:
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/login",
        json={"username": username, "password": password},
        timeout=15,
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", **JSON}


@pytest.fixture(scope="module")
def admin(platform: Platform) -> str:
    return login(platform, platform.seed_admin, platform.seed_admin_password)


@pytest.fixture(scope="module")
def student(platform: Platform) -> str:
    return login(platform, "student01", platform.seed_demo_password)


def unique_code(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def create_unit(platform: Platform, token: str, **overrides) -> httpx.Response:
    payload = {
        "code": unique_code("it-unit"),
        "name": f"集成测试单位{uuid.uuid4().hex[:6]}",
        "kind": "department",
        "description": "集成测试新增",
        "sort_order": 900,
        "reason": "集成测试新增单位",
        **overrides,
    }
    return httpx.post(
        f"{platform.gateway_url}/api/v1/units",
        headers=auth(token),
        json=payload,
        timeout=15,
    )


def test_seeded_units_are_listed_in_stable_order(platform: Platform, student: str) -> None:
    response = httpx.get(
        f"{platform.gateway_url}/api/v1/units?page_size=100", headers=auth(student), timeout=15
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 58
    orders = [item["sort_order"] for item in body["items"]]
    assert orders == sorted(orders)
    kinds = {item["kind"] for item in body["items"]}
    assert kinds <= {"department", "college"}
    # 种子数据是课程模拟快照，必须与管理员录入的数据区分开。
    assert {item["source"] for item in body["items"]} == {"simulation_snapshot"}


def test_seeded_topic_units_cover_all_topics(platform: Platform, student: str) -> None:
    topics = httpx.get(
        f"{platform.gateway_url}/api/v1/topics?page_size=100", headers=auth(student), timeout=15
    ).json()["items"]
    units = httpx.get(
        f"{platform.gateway_url}/api/v1/units?page_size=100", headers=auth(student), timeout=15
    ).json()["items"]
    links: list[dict] = []
    page = 1
    while True:
        response = httpx.get(
            f"{platform.gateway_url}/api/v1/topic-units?page={page}&page_size=100",
            headers=auth(student),
            timeout=15,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        links.extend(body["items"])
        if len(links) >= body["total"] or not body["items"]:
            break
        page += 1
    topic_codes = {item["id"]: item["code"] for item in topics}
    unit_codes = {item["id"]: item["code"] for item in units}
    active = {
        (topic_codes[item["topic_id"]], unit_codes[item["unit_id"]])
        for item in links
        if item["is_active"]
    }
    expected = {
        ("jwsw", "jwc"),
        ("xjzm", "jwc"),
        ("zsgl", "hqssfw"),
        ("stfw", "hqstfw"),
        ("stfw", "szyyzx"),
        ("wlzx", "szyyzx"),
        ("aqgl", "aqbwb"),
        ("hqwx", "hqwxsd"),
        ("hqwx", "hqwyfw"),
        ("sfbz", "jhcwc"),
        ("sfbz", "xsc"),
        ("jysx", "xsc"),
        ("xyjw", "zcsysc"),
        ("tsgfw", "tsg"),
        ("qt", "bgs"),
    }
    assert expected <= active
    college_codes = {item["code"] for item in units if item["kind"] == "college"}
    assert {("xyjw", code) for code in college_codes} <= active
    assert {code for code, _ in active} >= {
        "jwsw", "xjzm", "zsgl", "stfw", "wlzx", "aqgl",
        "hqwx", "sfbz", "jysx", "xyjw", "tsgfw", "qt",
    }


def test_unit_filters_and_pagination(platform: Platform, student: str) -> None:
    page = httpx.get(
        f"{platform.gateway_url}/api/v1/units?page=2&page_size=10",
        headers=auth(student),
        timeout=15,
    ).json()
    assert page["page"] == 2 and page["page_size"] == 10 and len(page["items"]) == 10

    colleges = httpx.get(
        f"{platform.gateway_url}/api/v1/units?kind=college&page_size=100",
        headers=auth(student),
        timeout=15,
    ).json()
    assert colleges["total"] >= 26
    assert all(item["kind"] == "college" for item in colleges["items"])

    keyword = httpx.get(
        f"{platform.gateway_url}/api/v1/units?q=教务", headers=auth(student), timeout=15
    ).json()
    assert keyword["total"] >= 1
    assert all("教务" in item["name"] or "教务" in item["code"] for item in keyword["items"])


def test_unit_detail_and_unknown_id(platform: Platform, student: str) -> None:
    detail = httpx.get(
        f"{platform.gateway_url}/api/v1/units/1", headers=auth(student), timeout=15
    )
    assert detail.status_code == 200
    assert detail.json()["code"] == "hqglzx"

    missing = httpx.get(
        f"{platform.gateway_url}/api/v1/units/999999", headers=auth(student), timeout=15
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND"


def test_topics_are_seeded(platform: Platform, student: str) -> None:
    response = httpx.get(
        f"{platform.gateway_url}/api/v1/topics?page_size=100", headers=auth(student), timeout=15
    )
    body = response.json()
    assert body["total"] >= 12
    names = {item["name"] for item in body["items"]}
    assert {"教务事务", "后勤维修", "其他"} <= names


def test_read_requires_login(platform: Platform) -> None:
    for path in ("/api/v1/units", "/api/v1/topics", "/api/v1/deadline-settings"):
        response = httpx.get(f"{platform.gateway_url}{path}", timeout=15)
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHENTICATED"
    calendar = httpx.get(
        f"{platform.gateway_url}/api/v1/calendar?start=2026-03-02&end=2026-03-08", timeout=15
    )
    assert calendar.status_code == 401


def test_calendar_default_weekend_rule(platform: Platform, student: str) -> None:
    # 2026-03-02 是周一，2026-03-07／08 是周末。
    response = httpx.get(
        f"{platform.gateway_url}/api/v1/calendar?start=2026-03-02&end=2026-03-08",
        headers=auth(student),
        timeout=15,
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["days"]) == 7
    assert body["workday_count"] == 5
    flags = {day["date"]: day["is_workday"] for day in body["days"]}
    assert flags["2026-03-07"] is False and flags["2026-03-08"] is False
    assert flags["2026-03-02"] is True


def test_seeded_real_holiday_and_adjusted_workdays(platform: Platform, student: str) -> None:
    """2026／2027 年国务院办公厅节假日与调休已作为工作日历例外预置，并标注来源。"""

    def window(start: str, end: str) -> dict:
        response = httpx.get(
            f"{platform.gateway_url}/api/v1/calendar?start={start}&end={end}",
            headers=auth(student),
            timeout=15,
        )
        assert response.status_code == 200, response.text
        return response.json()

    new_year = window("2026-01-01", "2026-01-04")
    assert new_year["workday_count"] == 1
    assert {day["date"]: day["is_workday"] for day in new_year["days"]} == {
        "2026-01-01": False,
        "2026-01-02": False,
        "2026-01-03": False,
        "2026-01-04": True,
    }
    assert all("国办发明电〔2025〕7号" in (day["note"] or "") for day in new_year["days"])

    spring = window("2026-02-14", "2026-02-23")
    assert spring["workday_count"] == 1
    spring_flags = {day["date"]: day["is_workday"] for day in spring["days"]}
    assert spring_flags["2026-02-14"] is True
    assert all(
        not spring_flags[day] for day in spring_flags if day != "2026-02-14"
    )

    labor = window("2026-05-01", "2026-05-09")
    assert labor["workday_count"] == 4
    labor_flags = {day["date"]: day["is_workday"] for day in labor["days"]}
    assert all(not labor_flags[f"2026-05-0{day}"] for day in range(1, 6))
    assert labor_flags["2026-05-09"] is True

    national = window("2026-09-20", "2026-10-10")
    assert national["workday_count"] == 11
    national_flags = {day["date"]: day["is_workday"] for day in national["days"]}
    assert national_flags["2026-09-20"] is True
    assert national_flags["2026-09-25"] is False
    assert national_flags["2026-10-01"] is False and national_flags["2026-10-07"] is False
    assert national_flags["2026-10-10"] is True

    # 清明节 2026-04-06 已种子化；管理员可覆盖该日说明与设置。
    qingming = window("2026-04-04", "2026-04-06")
    assert qingming["workday_count"] == 0
    assert all(
        day["is_workday"] is False and "清明节假期" in (day["note"] or "")
        for day in qingming["days"]
    )

    spring_2027 = window("2027-01-31", "2027-02-14")
    assert spring_2027["workday_count"] == 6
    spring_2027_flags = {day["date"]: day["is_workday"] for day in spring_2027["days"]}
    assert spring_2027_flags["2027-01-31"] is True
    assert spring_2027_flags["2027-02-05"] is False
    assert spring_2027_flags["2027-02-13"] is False
    assert spring_2027_flags["2027-02-14"] is True
    sourced_days = [
        day for day in spring_2027["days"] if day["date"] in ("2027-01-31", "2027-02-14")
    ]
    assert all("国办发明电〔2026〕10号" in (day["note"] or "") for day in sourced_days)


def test_reseed_calendar_preserves_admin_override(platform: Platform) -> None:
    """重复执行日历种子只补齐缺失项，不覆盖管理员对已有日期的修改。"""

    from sqlalchemy.orm import Session

    from directory_service import models as directory_models
    from directory_service.seed import seed_calendar

    engine = sa.create_engine(platform.role_url("directory"))
    target = date(2027, 1, 1)
    statement = sa.select(directory_models.CalendarRule).where(
        directory_models.CalendarRule.date == target
    )
    with Session(engine) as session:
        rule = session.scalar(statement)
        assert rule is not None
        original_workday, original_note = rule.is_workday, rule.note
        rule.is_workday = True
        rule.note = "管理员覆盖测试"
        session.commit()
    try:
        with Session(engine) as session:
            results = seed_calendar(session)
            session.commit()
            assert len(results) == 73
            assert all(status.startswith("已存在") for _, status in results)
            rule = session.scalar(statement)
            assert rule is not None
            assert rule.is_workday is True
            assert rule.note == "管理员覆盖测试"
    finally:
        with Session(engine) as session:
            rule = session.scalar(statement)
            if rule is not None:
                rule.is_workday = original_workday
                rule.note = original_note
                session.commit()
        engine.dispose()


def test_admin_sets_holiday_and_shift_workday(platform: Platform, student: str, admin: str) -> None:
    holiday = httpx.put(
        f"{platform.gateway_url}/api/v1/calendar/2026-04-06",
        headers=auth(admin),
        json={"is_workday": False, "note": "集成测试假日", "reason": "集成测试设置假日"},
        timeout=15,
    )
    assert holiday.status_code == 200, holiday.text
    assert holiday.json()["is_workday"] is False

    shift = httpx.put(
        f"{platform.gateway_url}/api/v1/calendar/2026-04-11",
        headers=auth(admin),
        json={"is_workday": True, "note": "集成测试调休", "reason": "集成测试设置调休"},
        timeout=15,
    )
    assert shift.status_code == 200
    assert shift.json()["is_workday"] is True

    window = httpx.get(
        f"{platform.gateway_url}/api/v1/calendar?start=2026-04-06&end=2026-04-12",
        headers=auth(student),
        timeout=15,
    ).json()
    flags = {day["date"]: day["is_workday"] for day in window["days"]}
    assert flags["2026-04-06"] is False  # 周一被设为休息
    assert flags["2026-04-11"] is True  # 周六被设为上班
    # 4 月 6 日至 12 日：5 个工作日，减 1 个假日、加 1 个调休，共 5 天。
    assert window["workday_count"] == 5

    reset = httpx.post(
        f"{platform.gateway_url}/api/v1/calendar/2026-04-11/reset",
        headers=auth(admin),
        json={"reason": "集成测试恢复调休"},
        timeout=15,
    )
    assert reset.status_code == 200
    assert reset.json()["is_workday"] is False
    again = httpx.post(
        f"{platform.gateway_url}/api/v1/calendar/2026-04-11/reset",
        headers=auth(admin),
        json={"reason": "集成测试重复恢复"},
        timeout=15,
    )
    assert again.status_code == 404


def test_calendar_window_bounds(platform: Platform, student: str) -> None:
    reversed_window = httpx.get(
        f"{platform.gateway_url}/api/v1/calendar?start=2026-05-10&end=2026-05-01",
        headers=auth(student),
        timeout=15,
    )
    assert reversed_window.status_code == 422
    assert "end" in reversed_window.json()["field_errors"]

    too_long = date(2026, 1, 1) + timedelta(days=400)
    long_window = httpx.get(
        f"{platform.gateway_url}/api/v1/calendar?start=2026-01-01&end={too_long.isoformat()}",
        headers=auth(student),
        timeout=15,
    )
    assert long_window.status_code == 422
    assert long_window.json()["code"] == "VALIDATION_FAILED"

    boundary = httpx.get(
        f"{platform.gateway_url}/api/v1/calendar?start=2026-01-01&end=2027-01-01",
        headers=auth(student),
        timeout=15,
    )
    assert boundary.status_code == 200
    assert len(boundary.json()["days"]) == 366


def test_deadline_setting_default_and_new_version(platform: Platform, student: str, admin: str) -> None:
    current = httpx.get(
        f"{platform.gateway_url}/api/v1/deadline-settings", headers=auth(student), timeout=15
    )
    assert current.status_code == 200
    assert current.json()["current"]["workdays"] == 3

    changed = httpx.put(
        f"{platform.gateway_url}/api/v1/deadline-settings",
        headers=auth(admin),
        json={"workdays": 5, "note": "集成测试改为 5 个工作日", "reason": "集成测试调整时限"},
        timeout=15,
    )
    assert changed.status_code == 200, changed.text
    new_version = changed.json()["version"]
    assert new_version >= 2 and changed.json()["workdays"] == 5

    after = httpx.get(
        f"{platform.gateway_url}/api/v1/deadline-settings", headers=auth(student), timeout=15
    ).json()
    assert after["current"]["workdays"] == 5
    assert {item["version"] for item in after["history"]} >= {1, new_version}

    same = httpx.put(
        f"{platform.gateway_url}/api/v1/deadline-settings",
        headers=auth(admin),
        json={"workdays": 5, "reason": "集成测试重复设置"},
        timeout=15,
    )
    assert same.status_code == 409

    restored = httpx.put(
        f"{platform.gateway_url}/api/v1/deadline-settings",
        headers=auth(admin),
        json={"workdays": 3, "note": "集成测试恢复默认", "reason": "集成测试恢复时限"},
        timeout=15,
    )
    assert restored.status_code == 200
    assert restored.json()["version"] > new_version


def test_student_and_staff_cannot_write_directory(platform: Platform, student: str) -> None:
    staff = login(platform, "staff01", platform.seed_demo_password)
    for token in (student, staff):
        response = create_unit(platform, token)
        assert response.status_code == 403
        assert response.json()["code"] == "FORBIDDEN_ROLE"


def test_admin_create_requires_reason_and_is_audited(platform: Platform, admin: str) -> None:
    short_reason = create_unit(platform, admin, reason="短")
    assert short_reason.status_code == 422
    assert "reason" in short_reason.json()["field_errors"]

    created = create_unit(platform, admin)
    assert created.status_code == 201, created.text
    unit = created.json()
    assert unit["is_active"] is True
    assert unit["source"] == "admin"

    audits = httpx.get(
        f"{platform.gateway_url}/api/v1/directory-audits"
        f"?entity_type=unit&entity_id={unit['id']}",
        headers=auth(admin),
        timeout=15,
    )
    assert audits.status_code == 200
    items = audits.json()["items"]
    assert items[0]["action"] == "create"
    assert items[0]["reason"] == "集成测试新增单位"
    assert items[0]["before_value"] is None
    assert items[0]["after_value"]["code"] == unit["code"]
    assert items[0]["request_id"]


def test_duplicate_unit_is_conflict_with_field_errors(platform: Platform, admin: str) -> None:
    created = create_unit(platform, admin)
    assert created.status_code == 201
    code = created.json()["code"]
    name = created.json()["name"]

    same_code = create_unit(platform, admin, code=code)
    assert same_code.status_code == 409
    assert same_code.json()["field_errors"]["code"]

    same_name = create_unit(platform, admin, name=name)
    assert same_name.status_code == 409
    assert same_name.json()["field_errors"]["name"]


def test_create_unit_is_idempotent(platform: Platform, admin: str) -> None:
    key = uuid.uuid4().hex
    payload = {
        "code": unique_code("it-idem"),
        "name": f"幂等单位{uuid.uuid4().hex[:6]}",
        "kind": "college",
        "reason": "集成测试幂等新增",
    }
    headers = {**auth(admin), "Idempotency-Key": key}
    first = httpx.post(
        f"{platform.gateway_url}/api/v1/units", headers=headers, json=payload, timeout=15
    )
    second = httpx.post(
        f"{platform.gateway_url}/api/v1/units", headers=headers, json=payload, timeout=15
    )
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["id"] == second.json()["id"]

    conflict = httpx.post(
        f"{platform.gateway_url}/api/v1/units",
        headers=headers,
        json={**payload, "kind": "department"},
        timeout=15,
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"


def test_update_unit_and_no_op_is_conflict(platform: Platform, admin: str) -> None:
    created = create_unit(platform, admin)
    assert created.json()["row_version"] == 1
    unit_id = created.json()["id"]
    updated = httpx.patch(
        f"{platform.gateway_url}/api/v1/units/{unit_id}",
        headers=auth(admin),
        json={
            "name": f"改名单位{uuid.uuid4().hex[:6]}",
            "expected_version": 1,
            "reason": "集成测试改名",
        },
        timeout=15,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["row_version"] == 2
    no_change = httpx.patch(
        f"{platform.gateway_url}/api/v1/units/{unit_id}",
        headers=auth(admin),
        json={
            "name": updated.json()["name"],
            "expected_version": updated.json()["row_version"],
            "reason": "集成测试重复改名",
        },
        timeout=15,
    )
    assert no_change.status_code == 409


def test_update_unit_rejects_stale_version(platform: Platform, admin: str) -> None:
    created = create_unit(platform, admin)
    unit_id = created.json()["id"]
    assert created.json()["row_version"] == 1
    first_name = f"并发修改A{uuid.uuid4().hex[:6]}"
    first = httpx.patch(
        f"{platform.gateway_url}/api/v1/units/{unit_id}",
        headers=auth(admin),
        json={
            "name": first_name,
            "expected_version": 1,
            "reason": "集成测试第一次修改",
        },
        timeout=15,
    )
    assert first.status_code == 200, first.text
    assert first.json()["row_version"] == 2

    stale_name = f"并发修改B{uuid.uuid4().hex[:6]}"
    stale = httpx.patch(
        f"{platform.gateway_url}/api/v1/units/{unit_id}",
        headers=auth(admin),
        json={
            "name": stale_name,
            "expected_version": 1,
            "reason": "集成测试过期版本修改",
        },
        timeout=15,
    )
    assert stale.status_code == 409
    assert stale.json()["message"] == "数据已被其他人修改，请刷新后重试"
    assert stale.json()["field_errors"]["expected_version"]

    detail = httpx.get(
        f"{platform.gateway_url}/api/v1/units/{unit_id}", headers=auth(admin), timeout=15
    )
    assert detail.status_code == 200
    assert detail.json()["name"] == first_name
    assert detail.json()["row_version"] == 2

    missing_version = httpx.patch(
        f"{platform.gateway_url}/api/v1/units/{unit_id}",
        headers=auth(admin),
        json={"name": stale_name, "reason": "集成测试缺少版本号"},
        timeout=15,
    )
    assert missing_version.status_code == 422
    assert "expected_version" in missing_version.json()["field_errors"]

    # 启停用也会推进版本，避免“打开编辑后管理员被停用，旧表单仍能覆盖”。
    disabled = httpx.post(
        f"{platform.gateway_url}/api/v1/units/{unit_id}/disable",
        headers=auth(admin),
        json={"reason": "集成测试停用单位推进版本"},
        timeout=15,
    )
    assert disabled.status_code == 200
    assert disabled.json()["row_version"] == 3
    stale_after_toggle = httpx.patch(
        f"{platform.gateway_url}/api/v1/units/{unit_id}",
        headers=auth(admin),
        json={
            "name": stale_name,
            "expected_version": 2,
            "reason": "集成测试启停用后版本过期",
        },
        timeout=15,
    )
    assert stale_after_toggle.status_code == 409
    assert stale_after_toggle.json()["message"] == "数据已被其他人修改，请刷新后重试"


def test_update_topic_rejects_stale_version(platform: Platform, admin: str) -> None:
    created = httpx.post(
        f"{platform.gateway_url}/api/v1/topics",
        headers=auth(admin),
        json={
            "code": unique_code("it-topic-lock"),
            "name": f"并发主题{uuid.uuid4().hex[:6]}",
            "description": "集成测试乐观锁主题",
            "sort_order": 901,
            "reason": "集成测试新增并发主题",
        },
        timeout=15,
    )
    assert created.status_code == 201, created.text
    topic_id = created.json()["id"]
    assert created.json()["row_version"] == 1

    first_name = f"并发主题A{uuid.uuid4().hex[:6]}"
    first = httpx.patch(
        f"{platform.gateway_url}/api/v1/topics/{topic_id}",
        headers=auth(admin),
        json={
            "name": first_name,
            "expected_version": 1,
            "reason": "集成测试第一次修改主题",
        },
        timeout=15,
    )
    assert first.status_code == 200, first.text
    assert first.json()["row_version"] == 2

    stale = httpx.patch(
        f"{platform.gateway_url}/api/v1/topics/{topic_id}",
        headers=auth(admin),
        json={
            "name": f"并发主题B{uuid.uuid4().hex[:6]}",
            "expected_version": 1,
            "reason": "集成测试过期版本修改主题",
        },
        timeout=15,
    )
    assert stale.status_code == 409
    assert stale.json()["message"] == "数据已被其他人修改，请刷新后重试"
    assert stale.json()["field_errors"]["expected_version"]

    detail = httpx.get(
        f"{platform.gateway_url}/api/v1/topics/{topic_id}", headers=auth(admin), timeout=15
    )
    assert detail.status_code == 200
    assert detail.json()["name"] == first_name
    assert detail.json()["row_version"] == 2


def test_disable_hides_unit_from_default_list(platform: Platform, admin: str, student: str) -> None:
    created = create_unit(platform, admin)
    unit_id = created.json()["id"]
    disabled = httpx.post(
        f"{platform.gateway_url}/api/v1/units/{unit_id}/disable",
        headers=auth(admin),
        json={"reason": "集成测试停用单位"},
        timeout=15,
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_active"] is False

    default_list = httpx.get(
        f"{platform.gateway_url}/api/v1/units?q={created.json()['name']}",
        headers=auth(student),
        timeout=15,
    ).json()
    assert default_list["total"] == 0

    with_inactive = httpx.get(
        f"{platform.gateway_url}/api/v1/units?include_inactive=true&q={created.json()['name']}",
        headers=auth(admin),
        timeout=15,
    ).json()
    assert with_inactive["total"] == 1
    assert with_inactive["items"][0]["is_active"] is False

    # 停用是状态变更，不物理删除：按 ID 仍能取到名称，历史咨询才不会丢引用。
    detail = httpx.get(
        f"{platform.gateway_url}/api/v1/units/{unit_id}", headers=auth(student), timeout=15
    )
    assert detail.status_code == 200
    assert detail.json()["name"] == created.json()["name"]

    duplicate_disable = httpx.post(
        f"{platform.gateway_url}/api/v1/units/{unit_id}/disable",
        headers=auth(admin),
        json={"reason": "集成测试重复停用"},
        timeout=15,
    )
    assert duplicate_disable.status_code == 409


def test_topic_lifecycle_and_association(platform: Platform, admin: str, student: str) -> None:
    code = unique_code("it-topic")
    created = httpx.post(
        f"{platform.gateway_url}/api/v1/topics",
        headers=auth(admin),
        json={
            "code": code,
            "name": f"集成测试主题{uuid.uuid4().hex[:6]}",
            "description": "集成测试",
            "sort_order": 900,
            "reason": "集成测试新增主题",
        },
        timeout=15,
    )
    assert created.status_code == 201, created.text
    topic_id = created.json()["id"]

    link = httpx.put(
        f"{platform.gateway_url}/api/v1/topic-units",
        headers=auth(admin),
        json={
            "topic_id": topic_id,
            "unit_id": 1,
            "is_active": True,
            "reason": "集成测试建立关联",
        },
        timeout=15,
    )
    assert link.status_code == 200, link.text
    assert link.json()["unit_name"] and link.json()["topic_name"]

    listed = httpx.get(
        f"{platform.gateway_url}/api/v1/topic-units?topic_id={topic_id}",
        headers=auth(student),
        timeout=15,
    ).json()
    assert listed["total"] == 1

    repeat = httpx.put(
        f"{platform.gateway_url}/api/v1/topic-units",
        headers=auth(admin),
        json={
            "topic_id": topic_id,
            "unit_id": 1,
            "is_active": True,
            "reason": "集成测试重复关联",
        },
        timeout=15,
    )
    assert repeat.status_code == 409

    unlink = httpx.put(
        f"{platform.gateway_url}/api/v1/topic-units",
        headers=auth(admin),
        json={
            "topic_id": topic_id,
            "unit_id": 1,
            "is_active": False,
            "reason": "集成测试解除关联",
        },
        timeout=15,
    )
    assert unlink.status_code == 200
    assert unlink.json()["is_active"] is False
    hidden = httpx.get(
        f"{platform.gateway_url}/api/v1/topic-units?topic_id={topic_id}",
        headers=auth(student),
        timeout=15,
    ).json()
    assert hidden["total"] == 0

    missing = httpx.put(
        f"{platform.gateway_url}/api/v1/topic-units",
        headers=auth(admin),
        json={
            "topic_id": 999999,
            "unit_id": 1,
            "is_active": True,
            "reason": "集成测试关联不存在主题",
        },
        timeout=15,
    )
    assert missing.status_code == 404

    disabled = httpx.post(
        f"{platform.gateway_url}/api/v1/topics/{topic_id}/disable",
        headers=auth(admin),
        json={"reason": "集成测试停用主题"},
        timeout=15,
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_active"] is False


def test_disabled_admin_is_rejected_by_directory(platform: Platform, admin: str) -> None:
    """目录的管理动作会用身份服务的内部投影复核，停用后旧令牌立刻不能在目录使用。"""

    username = f"it-admin-{uuid.uuid4().hex[:8]}"
    created = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users",
        headers=auth(admin),
        json={
            "username": username,
            "password": "second-admin-password-123",
            "display_name": "第二管理员",
            "role": "admin",
            "reason": "集成测试新增管理员",
        },
        timeout=15,
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["user_id"]

    second = login(platform, username, "second-admin-password-123")
    allowed = create_unit(platform, second)
    assert allowed.status_code == 201, allowed.text

    disabled = httpx.post(
        f"{platform.gateway_url}/api/v1/admin/users/{user_id}/disable",
        headers=auth(admin),
        json={"reason": "集成测试停用管理员"},
        timeout=15,
    )
    assert disabled.status_code == 200

    rejected = create_unit(platform, second)
    assert rejected.status_code == 403
    assert rejected.json()["code"] == "FORBIDDEN"


def test_internal_endpoints_require_token_and_hide_admin_fields(platform: Platform) -> None:
    direct = platform.url("directory")
    for path in ("/internal/units/1", "/internal/topics/1", "/internal/topic-units/1/1"):
        anonymous = httpx.get(f"{direct}{path}", timeout=15)
        assert anonymous.status_code == 401
        assert anonymous.json()["code"] == "INTERNAL_UNAUTHORIZED"

    unit = httpx.get(f"{direct}/internal/units/1", headers=INTERNAL, timeout=15)
    assert unit.status_code == 200
    body = unit.json()
    assert body["unit_id"] == 1 and body["code"] == "hqglzx"
    assert "created_by" not in body and "updated_by" not in body

    unassociated = httpx.get(f"{direct}/internal/topic-units/1/2", headers=INTERNAL, timeout=15)
    assert unassociated.status_code == 200
    assert unassociated.json()["associated"] in (True, False)

    window = httpx.get(
        f"{direct}/internal/calendar?start=2026-03-02&end=2026-03-08", headers=INTERNAL, timeout=15
    )
    assert window.status_code == 200
    assert window.json()["workday_count"] == 5

    deadline = httpx.get(f"{direct}/internal/deadline-settings", headers=INTERNAL, timeout=15)
    assert deadline.status_code == 200
    assert deadline.json()["current"]["workdays"] >= 1

    via_gateway = httpx.get(f"{platform.gateway_url}/internal/units/1", timeout=15)
    assert via_gateway.status_code == 404
