import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SERVICES_DIR = REPO_ROOT / "services"

PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


def make_record(consultation_id, *, unit_name="后勤管理服务中心", nodes=None):
    if nodes is None:
        nodes = [
            {
                "status": "已提交",
                "content": "食堂晚餐窗口太少，希望增加窗口。",
                "content_label": "问题",
                "occurred_at": "2025-04-30 12:00:00",
                "unit_label": "受理单位",
                "unit_name": unit_name,
                "images": [],
            },
            {
                "status": "已回复",
                "content": "已协调增加晚餐窗口，请关注食堂公告。",
                "content_label": "回复",
                "occurred_at": "2025-04-30 15:30:00",
                "unit_label": "回复单位",
                "unit_name": unit_name,
                "images": [],
            },
        ]
    return {
        "collected_at": "2025-05-01T10:00:00+08:00",
        "consultation_id": consultation_id,
        "source_url": f"https://example.invalid/consultations/{consultation_id}",
        "timeline": nodes,
        "unit_name": unit_name,
    }


@pytest.fixture
def imported_corpus(services, tmp_path):
    source_dir = tmp_path / "dataset"
    image_relative = "images/230001/0-0.png"
    image_path = source_dir / image_relative
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(PNG_BYTES)

    record_with_image = make_record("230001")
    record_with_image["timeline"][1]["images"] = [
        {
            "local_path": image_relative,
            "content_type": "image/png",
            "sha256": hashlib.sha256(PNG_BYTES).hexdigest(),
        }
    ]
    records = [
        record_with_image,
        make_record(
            "230002",
            unit_name="体育学院",
            nodes=[
                {
                    "status": "已提交",
                    "content": "体育场馆开放时间太短，希望延长。",
                    "content_label": "问题",
                    "occurred_at": "2025-04-30 08:00:00",
                    "unit_label": "受理单位",
                    "unit_name": "体育学院",
                    "images": [],
                }
            ],
        ),
        make_record(
            "230003",
            nodes=[
                {
                    "status": "已提交",
                    "content": "宿舍热水供应时间不合理。",
                    "content_label": "问题",
                    "occurred_at": "2025-04-29 10:00:00",
                    "unit_label": "受理单位",
                    "unit_name": "后勤管理服务中心",
                    "images": [],
                },
                {
                    "status": "已回复",
                    "content": "已调整热水供应时间。",
                    "content_label": "回复",
                    "occurred_at": "2025-04-29 14:00:00",
                    "unit_label": "回复单位",
                    "unit_name": "后勤管理服务中心",
                    "images": [],
                },
                {
                    "status": "已评价",
                    "content": "满意",
                    "content_label": "评价",
                    "occurred_at": "2025-04-29 18:00:00",
                    "unit_label": "提问人",
                    "unit_name": "",
                    "images": [],
                },
            ],
        ),
    ]
    source = source_dir / "conversations.json"
    source.write_text(
        json.dumps({"meta": {"schema_version": 1, "record_count": len(records)}, "records": records}, ensure_ascii=False),
        encoding="utf-8",
    )

    env = dict(services["env"]["knowledge"])
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "knowledge_service.import_data",
            "--source",
            str(source),
            "--upload-dir",
            str(services["upload_root"] / "knowledge"),
        ],
        cwd=SERVICES_DIR,
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return json.loads(completed.stdout.strip().splitlines()[-1])


def test_import_cli_reports_summary(imported_corpus):
    assert imported_corpus["records"] == 3
    assert imported_corpus["events"] == 6
    assert imported_corpus["images"] == 1
    assert imported_corpus["copied"] == 1
    assert imported_corpus["missing_images"] == 0
    assert imported_corpus["hash_mismatch"] == 0
    assert imported_corpus["bad_timestamps"] == 0
    assert imported_corpus["skipped_records"] == 0


def test_imported_qa_is_visible_through_the_gateway(api, register_student, imported_corpus):
    student = register_student(student_no="20210050", phone="13700000050")

    status, body, _ = api.get("/api/v1/knowledge/qa")
    assert status == 401
    assert body["error"]["code"] == "UNAUTHENTICATED"

    status, body, _ = api.get("/api/v1/knowledge/qa", headers=student["headers"])
    assert status == 200
    assert body["total"] == 3
    assert [item["consultation_id"] for item in body["items"]] == ["230001", "230002", "230003"]
    first = body["items"][0]
    assert first["unit_name"] == "后勤管理服务中心"
    assert first["question_excerpt"].startswith("食堂晚餐窗口")
    assert first["answer_excerpt"].startswith("已协调增加晚餐窗口")
    assert first["asked_at"] == "2025-04-30T04:00:00Z"
    assert first["image_count"] == 1

    # The gateway forwards the query string to the knowledge service.
    status, body, _ = api.get(
        "/api/v1/knowledge/qa?unit_name=%E4%BD%93%E8%82%B2%E5%AD%A6%E9%99%A2",
        headers=student["headers"],
    )
    assert status == 200
    assert body["total"] == 1
    assert body["items"][0]["consultation_id"] == "230002"

    status, body, _ = api.get(
        "/api/v1/knowledge/qa?status=closed", headers=student["headers"]
    )
    assert status == 200
    assert body["total"] == 1
    assert body["items"][0]["consultation_id"] == "230003"

    status, body, _ = api.get(
        "/api/v1/knowledge/qa?keyword=%E7%83%AD%E6%B0%B4", headers=student["headers"]
    )
    assert status == 200
    assert body["total"] == 1

    status, stats, _ = api.get("/api/v1/knowledge/stats", headers=student["headers"])
    assert status == 200
    assert stats["total"] == 3
    assert stats["unit_count"] == 2
    assert stats["image_count"] == 1
    assert stats["status_counts"] == {"submitted": 1, "replied": 1, "closed": 1}


def test_imported_qa_detail_and_images_through_the_gateway(
    api, register_student, staff_headers, imported_corpus, services
):
    student = register_student(student_no="20210051", phone="13700000051")

    status, listing, _ = api.get("/api/v1/knowledge/qa", headers=student["headers"])
    qa_id = next(item["id"] for item in listing["items"] if item["consultation_id"] == "230001")

    status, detail, _ = api.get(f"/api/v1/knowledge/qa/{qa_id}", headers=student["headers"])
    assert status == 200
    body = detail
    assert body["qa"]["consultation_id"] == "230001"
    assert body["qa"]["question"] == "食堂晚餐窗口太少，希望增加窗口。"
    assert [event["status_code"] for event in body["events"]] == ["submitted", "replied"]
    assert body["events"][0]["occurred_at"] == "2025-04-30T04:00:00Z"
    image = body["events"][1]["images"][0]
    assert image["original_name"] == "0-0.png"

    status, content, headers = api.get(
        f"/api/v1/knowledge/qa/{qa_id}/images/{image['id']}", headers=student["headers"]
    )
    assert status == 200
    assert content == PNG_BYTES
    assert headers["content-type"] == "image/png"

    # Staff accounts may read the imported corpus as well.
    status, staff_body, _ = api.get("/api/v1/knowledge/qa", headers=staff_headers)
    assert status == 200
    assert staff_body["total"] == 3

    stored = list((services["upload_root"] / "knowledge").rglob("*.png"))
    assert len(stored) == 1
    assert stored[0].read_bytes() == PNG_BYTES


def test_unknown_qa_returns_not_found_through_the_gateway(api, register_student):
    student = register_student(student_no="20210052", phone="13700000052")
    status, body, _ = api.get("/api/v1/knowledge/qa/999999", headers=student["headers"])
    assert status == 404
    assert body["error"]["code"] == "NOT_FOUND"
