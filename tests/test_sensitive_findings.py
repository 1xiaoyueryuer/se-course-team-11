"""FR-21 前半：敏感信息自动识别、管理员提示与人工确认后的公开版本更新。"""

import uuid

import httpx
import pytest

from conftest import Platform, ensure_topic_unit

STAFF_PASSWORD = "it-sensitive-staff-password-123"
PHONE = "13912345678"
ID_CARD = "330203200001011234"


def login(platform: Platform, username: str, password: str | None = None) -> str:
    response = httpx.post(
        f"{platform.gateway_url}/api/v1/auth/login",
        json={"username": username, "password": password or platform.seed_demo_password},
        timeout=15,
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def get(platform: Platform, token: str, path: str) -> httpx.Response:
    return httpx.get(f"{platform.gateway_url}{path}", headers=auth(token), timeout=15)


def post(platform: Platform, token: str, path: str, payload: dict | None = None) -> httpx.Response:
    return httpx.post(
        f"{platform.gateway_url}{path}",
        headers=auth(token),
        json=payload if payload is not None else {},
        timeout=15,
    )


def patch(platform: Platform, token: str, path: str, payload: dict) -> httpx.Response:
    return httpx.patch(
        f"{platform.gateway_url}{path}", headers=auth(token), json=payload, timeout=15
    )


@pytest.fixture(scope="module")
def admin(platform: Platform) -> str:
    return login(platform, platform.seed_admin, platform.seed_admin_password)


@pytest.fixture(scope="module")
def student(platform: Platform) -> str:
    return login(platform, "student01")


@pytest.fixture(scope="module")
def staff_context(platform: Platform, admin: str) -> tuple[str, dict]:
    units = get(platform, admin, "/api/v1/units?page_size=100").json()["items"]
    topics = get(platform, admin, "/api/v1/topics?page_size=100").json()["items"]
    unit = next(item for item in units if item["is_active"])
    topic = next(item for item in topics if item["is_active"])
    username = f"it-sensitive-staff-{uuid.uuid4().hex[:8]}"
    created = post(
        platform,
        admin,
        "/api/v1/admin/users",
        {
            "username": username,
            "password": STAFF_PASSWORD,
            "display_name": "敏感识别测试经办",
            "role": "staff",
            "unit_id": unit["id"],
            "identity_category": "工作人员",
            "reason": "敏感信息识别集成测试预置经办人员",
        },
    )
    assert created.status_code == 201, created.text
    ensure_topic_unit(platform, admin, topic_id=topic["id"], unit_id=unit["id"])
    staff = login(platform, username, STAFF_PASSWORD)
    return staff, {"unit_id": unit["id"], "topic_id": topic["id"]}


def submit(
    platform: Platform, student: str, context: dict, content: str, *, visibility: str = "public"
) -> int:
    response = post(
        platform,
        student,
        "/api/v1/consultations",
        {
            "type": "repair",
            "topic_id": context["topic_id"],
            "unit_id": context["unit_id"],
            "content": content,
            "visibility": visibility,
            "identity_visible_to_unit": False,
            "phone_included": False,
            "image_ids": [],
            "confirm_visibility": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["consultation_id"]


def pending_for(platform: Platform, admin: str, consultation_id: int) -> list[dict]:
    response = get(platform, admin, "/api/v1/admin/sensitive-findings?status=pending&page_size=100")
    assert response.status_code == 200, response.text
    return [item for item in response.json()["items"] if item["consultation_id"] == consultation_id]


def close_public(platform: Platform, student: str, staff: str, consultation_id: int, reply: str) -> None:
    assert post(platform, staff, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200
    response = post(
        platform,
        staff,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": reply},
    )
    assert response.status_code == 200, response.text


def test_detection_creates_admin_prompt_and_redact_updates_public_version(
    platform: Platform, admin: str, student: str, staff_context: tuple[str, dict]
) -> None:
    staff, context = staff_context
    original = (
        f"宿舍空调不制冷，请联系我：电话 {PHONE}，学号 2026123456，"
        f"身份证 {ID_CARD}，邮箱 zhangsan@example.com。"
    )
    consultation_id = submit(platform, student, context, original)

    # 角色边界：学生不能读取管理员敏感信息提示。
    assert get(platform, student, "/api/v1/admin/sensitive-findings").status_code == 403

    findings = pending_for(platform, admin, consultation_id)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["source_type"] == "public_content"
    assert finding["source_label"] == "正文"
    assert {match["type"] for match in finding["matches"]} >= {
        "phone",
        "student_no",
        "id_card",
        "email",
    }
    assert "139****5678" in {match["snippet"] for match in finding["matches"]}
    assert all("start" not in match and "end" not in match for match in finding["matches"])
    assert PHONE in finding["original_text"]
    assert PHONE not in finding["suggested_redacted_text"]
    assert "****" in finding["suggested_redacted_text"]
    # 自动识别不修改正文，也不阻断提交。
    owner_detail = get(platform, student, f"/api/v1/me/consultations/{consultation_id}").json()
    assert owner_detail["content"] == original
    assert owner_detail["public_content"] == original

    # 内容改为无敏感信息后，旧待确认提示自动失效。
    clean = "宿舍空调不制冷，希望后勤安排检修。"
    edited = patch(platform, student, f"/api/v1/consultations/{consultation_id}", {"content": clean})
    assert edited.status_code == 200, edited.text
    assert pending_for(platform, admin, consultation_id) == []
    superseded = get(
        platform, admin, "/api/v1/admin/sensitive-findings?status=superseded&page_size=100"
    ).json()["items"]
    assert any(
        item["consultation_id"] == consultation_id and item["status"] == "superseded"
        for item in superseded
    )

    # 重新写入敏感内容并办结公开，管理员确认打码后公开版本更新、原文保留。
    edited = patch(platform, student, f"/api/v1/consultations/{consultation_id}", {"content": original})
    assert edited.status_code == 200, edited.text
    findings = pending_for(platform, admin, consultation_id)
    assert len(findings) == 1
    close_public(platform, student, staff, consultation_id, "后勤已安排检修。")

    before_public = get(platform, student, f"/api/v1/public/consultations/{consultation_id}")
    assert before_public.status_code == 200
    assert PHONE in before_public.json()["question"]

    redacted_text = "宿舍空调不制冷，请联系后勤安排检修。"
    redacted = post(
        platform,
        admin,
        f"/api/v1/admin/sensitive-findings/{findings[0]['id']}/redact",
        {"redacted_content": redacted_text, "reason": "隐藏个人电话与证件信息"},
    )
    assert redacted.status_code == 200, redacted.text
    body = redacted.json()
    assert body["finding"]["status"] == "resolved"
    assert body["finding"]["resolution_action"] == "redact"
    assert body["publication_action"] == "replaced"

    public_detail = get(platform, student, f"/api/v1/public/consultations/{consultation_id}").json()
    assert public_detail["question"] == redacted_text
    assert public_detail["redacted"] is True
    assert PHONE not in str(public_detail)
    owner_detail = get(platform, student, f"/api/v1/me/consultations/{consultation_id}").json()
    assert owner_detail["content"] == original
    assert owner_detail["public_content"] == redacted_text

    # 确认打码后仍可再次修改当前公开文本，原文继续保留。
    edited_public = "宿舍空调不制冷，请联系后勤安排检修（已再次修改）。"
    revised = patch(
        platform,
        admin,
        f"/api/v1/admin/sensitive-findings/{findings[0]['id']}/public-text",
        {"public_text": edited_public, "reason": "再次调整公开表述"},
    )
    assert revised.status_code == 200, revised.text
    assert revised.json()["finding"]["status"] == "resolved"
    assert revised.json()["publication_action"] == "replaced"
    public_detail = get(platform, student, f"/api/v1/public/consultations/{consultation_id}").json()
    assert public_detail["question"] == edited_public
    owner_detail = get(platform, student, f"/api/v1/me/consultations/{consultation_id}").json()
    assert owner_detail["content"] == original
    assert owner_detail["public_content"] == edited_public


def test_progress_and_final_reply_actions_redact_ignore_restrict(
    platform: Platform, admin: str, student: str, staff_context: tuple[str, dict]
) -> None:
    staff, context = staff_context
    consultation_id = submit(platform, student, context, "宿舍网络端口松动，希望安排检修。")

    # 先通过管理员直接认领并发布带手机号的阶段进展？单位端 staff 已归属单位，可直接认领。
    assert post(platform, staff, f"/api/v1/consultations/{consultation_id}/claim").status_code == 200
    progress = post(
        platform,
        staff,
        f"/api/v1/consultations/{consultation_id}/progress",
        {"content": f"已联系学生，电话 {PHONE}，安排上门检查。"},
    )
    assert progress.status_code == 200, progress.text
    progress_2 = post(
        platform,
        staff,
        f"/api/v1/consultations/{consultation_id}/progress",
        {"content": "二次联系说明：备用手机 13800138000 已登记。"},
    )
    assert progress_2.status_code == 200, progress_2.text
    reply = post(
        platform,
        staff,
        f"/api/v1/consultations/{consultation_id}/final-reply",
        {"content": f"已处理完毕，联系人证件号 {ID_CARD}。"},
    )
    assert reply.status_code == 200, reply.text

    findings = pending_for(platform, admin, consultation_id)
    assert len(findings) == 3  # 两条阶段进展 + 一条最终答复
    progress_findings = sorted(
        [item for item in findings if item["source_label"] == "阶段进展"],
        key=lambda item: item["source_id"] or 0,
    )
    final_finding = next(item for item in findings if item["source_type"] == "final_reply")
    assert len(progress_findings) == 2
    assert final_finding["source_id"] is not None

    # 打码阶段进展：只改 public_body，公开详情不再出现该手机号。
    first_progress = progress_findings[0]
    redacted = post(
        platform,
        admin,
        f"/api/v1/admin/sensitive-findings/{first_progress['id']}/redact",
        {"redacted_content": "已联系学生并安排上门检查。", "reason": "隐藏学生联系电话"},
    )
    assert redacted.status_code == 200, redacted.text
    public_detail = get(platform, student, f"/api/v1/public/consultations/{consultation_id}").json()
    progress_texts = [event["text"] for event in public_detail["events"] if event["event_type"] == "progress"]
    assert "已联系学生并安排上门检查。" in progress_texts
    assert PHONE not in str(public_detail)

    # 原因过短被拒绝；正确填写后忽略第二条进展提示，公开内容保持不变。
    short = post(
        platform,
        admin,
        f"/api/v1/admin/sensitive-findings/{progress_findings[1]['id']}/ignore",
        {"reason": "短"},
    )
    assert short.status_code == 422
    ignored = post(
        platform,
        admin,
        f"/api/v1/admin/sensitive-findings/{progress_findings[1]['id']}/ignore",
        {"reason": "已确认属于公开办公说明"},
    )
    assert ignored.status_code == 200, ignored.text
    assert ignored.json()["finding"]["status"] == "ignored"
    assert ignored.json()["publication_action"] == "none"

    # 对最终答复转受限：公开接口立即不可见。
    restricted = post(
        platform,
        admin,
        f"/api/v1/admin/sensitive-findings/{final_finding['id']}/restrict",
        {"reason": "答复包含他人证件号码"},
    )
    assert restricted.status_code == 200, restricted.text
    assert restricted.json()["finding"]["resolution_action"] == "restrict"
    assert restricted.json()["publication_action"] == "retracted"
    assert get(platform, student, f"/api/v1/public/consultations/{consultation_id}").status_code == 404


def test_public_contact_record_and_evaluation_are_scanned_and_redacted(
    platform: Platform, admin: str, student: str, staff_context: tuple[str, dict]
) -> None:
    staff, context = staff_context
    email = "student01@example.com"
    consultation_id = submit(platform, student, context, "宿舍网络端口松动，希望安排检修。")
    close_public(platform, student, staff, consultation_id, "已安排检修并恢复网络。")

    # 非公开联系记录不进入自动提示与公开厅。
    private_contact = post(
        platform,
        staff,
        f"/api/v1/consultations/{consultation_id}/contact-records",
        {"method": "onsite", "result": f"内部备注证件 {ID_CARD}", "is_public": False},
    )
    assert private_contact.status_code == 201, private_contact.text
    assert pending_for(platform, admin, consultation_id) == []

    public_contact_text = f"已现场联系学生，预留电话 {PHONE}，确认上门时间。"
    contact = post(
        platform,
        staff,
        f"/api/v1/consultations/{consultation_id}/contact-records",
        {"method": "onsite", "result": public_contact_text, "is_public": True},
    )
    assert contact.status_code == 201, contact.text
    public_evaluation_text = f"处理很及时，后续可联系 {email}。"
    evaluation = post(
        platform,
        student,
        f"/api/v1/consultations/{consultation_id}/evaluations",
        {"rating": 5, "comment": public_evaluation_text, "is_public": True},
    )
    assert evaluation.status_code == 201, evaluation.text

    findings = pending_for(platform, admin, consultation_id)
    contact_finding = next(item for item in findings if item["source_label"] == "联系记录")
    evaluation_finding = next(item for item in findings if item["source_label"] == "评价")
    assert PHONE in contact_finding["original_text"]
    assert "phone" in {match["type"] for match in contact_finding["matches"]}
    assert PHONE not in contact_finding["suggested_redacted_text"]
    assert email in evaluation_finding["original_text"]
    assert "email" in {match["type"] for match in evaluation_finding["matches"]}
    assert email not in evaluation_finding["suggested_redacted_text"]

    redacted_contact_text = "已现场联系学生（联系方式已隐去），确认上门时间。"
    redacted_contact = post(
        platform,
        admin,
        f"/api/v1/admin/sensitive-findings/{contact_finding['id']}/redact",
        {"redacted_content": redacted_contact_text, "reason": "隐藏公开联系记录中的手机号"},
    )
    assert redacted_contact.status_code == 200, redacted_contact.text
    redacted_evaluation_text = "处理很及时（联系方式已隐去）。"
    redacted_evaluation = post(
        platform,
        admin,
        f"/api/v1/admin/sensitive-findings/{evaluation_finding['id']}/redact",
        {"redacted_content": redacted_evaluation_text, "reason": "隐藏公开评价中的邮箱"},
    )
    assert redacted_evaluation.status_code == 200, redacted_evaluation.text

    public_detail = get(
        platform, student, f"/api/v1/public/consultations/{consultation_id}"
    ).json()
    assert public_detail["redacted"] is True
    assert public_detail["contact_records"][0]["result"] == redacted_contact_text
    assert public_detail["evaluations"][0]["comment"] == redacted_evaluation_text
    public_text = str(public_detail)
    assert PHONE not in public_text
    assert email not in public_text

    # 内部原文与授权详情保留，公开版本单独更新。
    staff_detail = get(
        platform, staff, f"/api/v1/unit/consultations/{consultation_id}"
    ).json()
    staff_public_contact = next(
        item
        for item in staff_detail["contact_records"]
        if item["result"] == public_contact_text
    )
    assert staff_public_contact["result"] != public_detail["contact_records"][0]["result"]
    assert staff_detail["contact_records"][0]["result"] == f"内部备注证件 {ID_CARD}"
    assert staff_detail["evaluations"][0]["comment"] == public_evaluation_text
    assert staff_detail["evaluations"][0]["comment"] != public_detail["evaluations"][0]["comment"]
