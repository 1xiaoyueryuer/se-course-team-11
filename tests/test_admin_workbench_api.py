"""管理员咨询处置台与常见问题审批页所依赖的接口补全测试。

覆盖管理员单条咨询完整详情（FR-16）：完整内部原文、公开版本、学生最小投影、
受限电话仅管理员可见、角色边界与不存在语义；以及常见问题审批页使用的管理员
待审批列表、审批理由与审批后状态流转。真实 PostgreSQL＋真实 uvicorn 进程。
"""

from __future__ import annotations

import httpx
import pytest

from conftest import Platform, ensure_topic_unit

FULL_ORIGINAL = (
    "【完整原文验证】教学楼三楼东侧走廊的照明设备夜间持续闪烁，已影响晚自习与通行安全。"
    "学生已向值班室口头反映两次但尚未修复，希望后勤管理服务中心尽快安排电工全面排查线路、"
    "更换故障镇流器与损坏灯管，并在处理完成后说明预计工期与恢复情况。以上为原始正文，"
    "管理员详情必须完整展示，不得只返回列表摘要或公开版本。"
)


def login(platform: Platform, username: str, password: str | None = None) -> str:
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/login",
        json={
            "username": username,
            "password": password or platform.seed_demo_password,
        },
        timeout=15,
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def get(platform: Platform, token: str, path: str, *, params: dict | None = None) -> httpx.Response:
    return httpx.get(
        f"{platform.gateway_url}{path}", headers=auth(token), params=params, timeout=20
    )


def post(platform: Platform, token: str, path: str, payload: dict | None = None) -> httpx.Response:
    return httpx.post(
        f"{platform.gateway_url}{path}",
        headers=auth(token),
        json=payload if payload is not None else {},
        timeout=20,
    )


def patch(platform: Platform, token: str, path: str, payload: dict) -> httpx.Response:
    return httpx.patch(
        f"{platform.gateway_url}{path}",
        headers=auth(token),
        json=payload,
        timeout=20,
    )


@pytest.fixture(scope="module")
def admin(platform: Platform) -> str:
    return login(platform, platform.seed_admin, platform.seed_admin_password)


@pytest.fixture(scope="module")
def student(platform: Platform) -> str:
    return login(platform, "student01")


@pytest.fixture(scope="module")
def staff(platform: Platform) -> str:
    return login(platform, "staff01")


@pytest.fixture(scope="module")
def staff_me(platform: Platform, staff: str) -> dict:
    response = get(platform, staff, "/api/v1/auth/me")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["role"] == "staff" and body["unit_id"] is not None
    return body


@pytest.fixture(scope="module")
def context(platform: Platform, admin: str, staff_me: dict) -> dict[str, int]:
    topics = get(platform, admin, "/api/v1/topics", params={"page_size": 100})
    assert topics.status_code == 200
    assert topics.json()["items"]
    context = {"unit_id": int(staff_me["unit_id"]), "topic_id": int(topics.json()["items"][0]["id"])}
    ensure_topic_unit(
        platform, admin, topic_id=context["topic_id"], unit_id=context["unit_id"]
    )
    return context


def submit(
    platform: Platform,
    student: str,
    context: dict[str, int],
    *,
    content: str = FULL_ORIGINAL,
    visibility: str = "restricted",
) -> int:
    response = post(
        platform,
        student,
        "/api/v1/consultations",
        {
            "type": "consultation",
            "topic_id": context["topic_id"],
            "unit_id": context["unit_id"],
            "content": content,
            "visibility": visibility,
            "identity_visible_to_unit": True,
            "phone_included": True,
            "image_ids": [],
            "confirm_visibility": True,
        },
    )
    assert response.status_code == 201, response.text
    return int(response.json()["consultation_id"])


def test_admin_detail_returns_complete_original_and_enforces_role(
    platform: Platform,
    admin: str,
    student: str,
    staff: str,
    staff_me: dict,
    context: dict[str, int],
) -> None:
    assert len(FULL_ORIGINAL) > 100
    consultation_id = submit(platform, student, context)

    # 非管理员即使在同一个对象的其它路径有权限，也不能读取管理员完整详情。
    for token in (student, staff):
        denied = get(platform, token, f"/api/v1/admin/consultations/{consultation_id}")
        assert denied.status_code == 403
        assert denied.json()["code"] == "FORBIDDEN_ROLE"
    anonymous = httpx.get(
        f"{platform.gateway_url}/api/v1/admin/consultations/{consultation_id}", timeout=15
    )
    assert anonymous.status_code == 401

    detail_response = get(platform, admin, f"/api/v1/admin/consultations/{consultation_id}")
    assert detail_response.status_code == 200, detail_response.text
    detail = detail_response.json()
    assert detail["id"] == consultation_id
    assert detail["status"] == "pending" and detail["claimed"] is False
    assert detail["claimed_by"] is None
    # 完整原文，不是列表摘要或公开打码版本。
    assert detail["content"] == FULL_ORIGINAL
    assert detail["public_content"] == FULL_ORIGINAL
    assert len(detail["content"]) > 100
    assert detail["visibility"] == "restricted"
    assert detail["phone_included"] is True
    assert detail["identity_visible_to_unit"] is True
    # 受限电话和学生最小投影只经管理员角色投影给出。
    assert detail["phone"] == "13900000001"
    assert detail["student_id"] > 0
    assert detail["student"] is not None
    assert detail["student"]["student_no"] == "20260001"
    # 新提交的内部原文事件包含完整正文，不是摘要。
    created_events = [event for event in detail["events"] if event["event_type"] == "created"]
    assert len(created_events) == 1
    assert created_events[0]["body"] == FULL_ORIGINAL
    assert created_events[0]["visibility"] == "internal"
    for key in (
        "evaluations",
        "rectifications",
        "contact_records",
        "images",
        "final_reply",
        "stage_due_at",
        "row_version",
    ):
        assert key in detail

    # 管理员列表仍只给摘要，不把完整原文混进分页列表。
    listed = get(platform, admin, "/api/v1/admin/consultations", params={"page_size": 100})
    assert listed.status_code == 200
    listed_row = next(row for row in listed.json()["items"] if row["id"] == consultation_id)
    assert len(listed_row["summary"]) < len(FULL_ORIGINAL)
    assert "content" not in listed_row

    # 经办人员认领后，管理员仍能查看完整原文、认领人 ID 与新增的办理事件。
    claimed = post(platform, staff, f"/api/v1/consultations/{consultation_id}/claim")
    assert claimed.status_code == 200, claimed.text
    after_claim = get(platform, admin, f"/api/v1/admin/consultations/{consultation_id}").json()
    assert after_claim["status"] == "processing"
    assert after_claim["claimed"] is True
    assert after_claim["claimed_by"] == staff_me["user_id"]
    assert after_claim["content"] == FULL_ORIGINAL
    assert any(event["event_type"] == "claimed" for event in after_claim["events"])

    # 不泄露成 500：不存在的咨询统一 404。
    missing = get(platform, admin, "/api/v1/admin/consultations/99999999")
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND"

    # 防回归：静态路径 /admin/consultations/images 必须命中图片打码列表路由，
    # 不能被 /admin/consultations/{consultation_id} 抢占并解析成整数失败（422）。
    assert get(platform, student, "/api/v1/admin/consultations/images").status_code == 403
    assert get(platform, staff, "/api/v1/admin/consultations/images").status_code == 403
    images_list = get(
        platform, admin, "/api/v1/admin/consultations/images", params={"page_size": 100}
    )
    assert images_list.status_code == 200, images_list.text
    assert "items" in images_list.json()


def test_faq_pending_list_decision_and_reason(
    platform: Platform,
    admin: str,
    student: str,
    staff: str,
    staff_me: dict,
    context: dict[str, int],
) -> None:
    consultation_id = submit(
        platform,
        student,
        context,
        content="宿舍区热水供应在晚间高峰时段频繁中断，希望后勤排查供水设备并及时修复。",
        visibility="public",
    )
    assert post(platform, staff, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200
    replied = post(
        platform,
        staff,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": "已完成供水设备检修并启用备用加热机组，晚间热水供应恢复正常。"},
    )
    assert replied.status_code == 200, replied.text

    reason = "该问题在多个宿舍楼重复出现，公开答复完整，建议列为常见问题"
    nominated = post(
        platform,
        staff,
        "/api/v1/faq/nominations",
        {"consultation_id": consultation_id, "reason": reason},
    )
    assert nominated.status_code == 201, nominated.text
    nomination_id = int(nominated.json()["id"])

    # 管理员审批页默认的待审批列表。
    pending_response = get(
        platform, admin, "/api/v1/faq/nominations", params={"status": "pending", "page_size": 100}
    )
    assert pending_response.status_code == 200, pending_response.text
    pending_item = next(
        item for item in pending_response.json()["items"] if item["id"] == nomination_id
    )
    assert pending_item["status"] == "pending"
    assert pending_item["consultation_id"] == consultation_id
    assert pending_item["unit_id"] == context["unit_id"]
    assert pending_item["proposer_id"] == staff_me["user_id"]
    assert pending_item["reason"] == reason
    assert pending_item["decided_at"] is None and pending_item["decision_reason"] is None

    # 审批页通过现有管理员详情接口核对原文与公开答复。
    target = get(platform, admin, f"/api/v1/admin/consultations/{consultation_id}")
    assert target.status_code == 200
    target_body = target.json()
    assert target_body["status"] == "closed"
    assert target_body["final_reply"] == "已完成供水设备检修并启用备用加热机组，晚间热水供应恢复正常。"

    # 普通经办人员不能审批；过短的审批理由被字段级校验拒绝。
    forbidden = patch(
        platform,
        staff,
        f"/api/v1/faq/nominations/{nomination_id}",
        {"status": "approved", "decision_reason": "普通经办人员不能审批"},
    )
    assert forbidden.status_code == 403
    too_short = patch(
        platform,
        admin,
        f"/api/v1/faq/nominations/{nomination_id}",
        {"status": "approved", "decision_reason": "同意"},
    )
    assert too_short.status_code == 422
    assert "decision_reason" in too_short.json()["field_errors"]

    decision_reason = "内容具有共性且公开答复完整，可复用为常见问题"
    approved = patch(
        platform,
        admin,
        f"/api/v1/faq/nominations/{nomination_id}",
        {"status": "approved", "decision_reason": decision_reason},
    )
    assert approved.status_code == 200, approved.text
    approved_body = approved.json()
    assert approved_body["status"] == "approved"
    assert approved_body["decision_reason"] == decision_reason
    assert approved_body["decided_by"] is not None
    assert approved_body["decided_at"] is not None

    # 同意后从待审批列表移除，可在已同意列表查到；公开常见问题立即生效。
    pending_after = get(
        platform, admin, "/api/v1/faq/nominations", params={"status": "pending", "page_size": 100}
    ).json()
    assert nomination_id not in {item["id"] for item in pending_after["items"]}
    approved_list = get(
        platform, admin, "/api/v1/faq/nominations", params={"status": "approved", "page_size": 100}
    ).json()
    assert nomination_id in {item["id"] for item in approved_list["items"]}

    # 重复审批返回 409，页面刷新后只读显示结果与理由。
    repeated = patch(
        platform,
        admin,
        f"/api/v1/faq/nominations/{nomination_id}",
        {"status": "rejected", "decision_reason": "已决定后不能再改"},
    )
    assert repeated.status_code == 409
    public_faq = get(platform, student, "/api/v1/faq", params={"page_size": 100})
    assert public_faq.status_code == 200
    assert any(item["id"] == consultation_id and item["faq"] is True for item in public_faq.json()["items"])

    # 另一个可审批场景：拒绝并保留理由（使用新咨询避免与已同意记录冲突）。
    rejected_target = submit(
        platform,
        student,
        context,
        content="教学楼一侧的饮水机出水偏小，希望检查滤芯是否需要更换。",
        visibility="public",
    )
    assert post(platform, admin, f"/api/v1/admin/consultations/{rejected_target}/direct-close", {"reason": "用于测试拒绝路径的已关闭咨询", "note": "测试准备：已关闭"}).status_code == 200
    rejected_req = post(
        platform,
        staff,
        "/api/v1/faq/nominations",
        {"consultation_id": rejected_target, "reason": "饮水机出水偏小，建议记录为常见问题候选"},
    )
    assert rejected_req.status_code == 201, rejected_req.text
    rejection_reason = "更偏向个案维修记录，不具备普遍复用价值，不列为常见问题"
    rejected = patch(
        platform,
        admin,
        f"/api/v1/faq/nominations/{rejected_req.json()['id']}",
        {"status": "rejected", "decision_reason": rejection_reason},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["decision_reason"] == rejection_reason
    assert rejected.json()["decided_at"] is not None
