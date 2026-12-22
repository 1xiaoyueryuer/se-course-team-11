from datetime import datetime, timezone

from knowledge_service.import_data import import_conversations
from qa_dataset import PNG_BYTES, make_record, write_dataset, write_png


def _import_fixture(tmp_path, monkeypatch, records, *, images=None):
    """Import fixture records with the knowledge UPLOAD_DIR pointed at tmp_path."""
    source_dir = tmp_path / "dataset"
    for path, data in (images or {}).items():
        write_png(source_dir, path, data)
    source = write_dataset(source_dir, records)
    from knowledge_service.config import get_settings

    monkeypatch.setattr(get_settings(), "upload_dir", str(tmp_path / "upload"))
    return import_conversations(source)


def test_qa_list_requires_login(client):
    response = client.get("/api/v1/knowledge/qa")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"

    stats = client.get("/api/v1/knowledge/stats")
    assert stats.status_code == 401


def test_qa_list_filters_sorts_and_paginates(client, student, tmp_path, monkeypatch):
    records = [
        make_record("220001", unit_name="后勤管理服务中心"),
        make_record(
            "220002",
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
        make_record("220003", unit_name="后勤管理服务中心"),
    ]
    _import_fixture(tmp_path, monkeypatch, records)

    listing = client.get("/api/v1/knowledge/qa", headers=student.headers)
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 20
    assert [item["consultation_id"] for item in body["items"]] == ["220003", "220001", "220002"]
    item = body["items"][0]
    assert item["unit_name"] == "后勤管理服务中心"
    assert item["status"] == "replied"
    assert item["question_excerpt"] == "食堂晚餐窗口太少了，希望增加窗口。"
    assert item["answer_excerpt"] == "已协调增加晚餐窗口，请关注食堂公告。"
    assert item["asked_at"] == "2025-04-30T04:00:00Z"
    assert item["answered_at"] == "2025-04-30T07:30:00Z"
    assert item["event_count"] == 2
    assert item["image_count"] == 0
    assert "question" not in item

    by_unit = client.get(
        "/api/v1/knowledge/qa",
        params={"unit_name": "体育学院"},
        headers=student.headers,
    )
    assert by_unit.json()["total"] == 1
    assert by_unit.json()["items"][0]["consultation_id"] == "220002"

    by_status = client.get(
        "/api/v1/knowledge/qa", params={"status": "submitted"}, headers=student.headers
    )
    assert by_status.json()["total"] == 1
    assert by_status.json()["items"][0]["consultation_id"] == "220002"

    by_keyword = client.get(
        "/api/v1/knowledge/qa", params={"keyword": "场馆"}, headers=student.headers
    )
    assert by_keyword.json()["total"] == 1

    answer_keyword = client.get(
        "/api/v1/knowledge/qa", params={"keyword": "食堂公告"}, headers=student.headers
    )
    assert answer_keyword.json()["total"] == 2

    oldest = client.get(
        "/api/v1/knowledge/qa", params={"sort": "oldest"}, headers=student.headers
    )
    assert [item["consultation_id"] for item in oldest.json()["items"]] == [
        "220002",
        "220001",
        "220003",
    ]

    page_two = client.get(
        "/api/v1/knowledge/qa",
        params={"page": 2, "page_size": 2},
        headers=student.headers,
    )
    assert page_two.json()["total"] == 3
    assert [item["consultation_id"] for item in page_two.json()["items"]] == ["220002"]

    assert (
        client.get(
            "/api/v1/knowledge/qa", params={"page_size": 51}, headers=student.headers
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/api/v1/knowledge/qa", params={"status": "unknown"}, headers=student.headers
        ).status_code
        == 422
    )


def test_qa_detail_returns_full_timeline_and_images(client, student, tmp_path, monkeypatch):
    checksum = write_png(tmp_path / "dataset", "images/220010/0-0.png")
    record = make_record("220010")
    record["timeline"][1]["images"] = [
        {"local_path": "images/220010/0-0.png", "content_type": "image/png", "sha256": checksum}
    ]
    _import_fixture(tmp_path, monkeypatch, [record])

    listing = client.get("/api/v1/knowledge/qa", headers=student.headers)
    qa_id = listing.json()["items"][0]["id"]
    detail = client.get(f"/api/v1/knowledge/qa/{qa_id}", headers=student.headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["qa"]["consultation_id"] == "220010"
    assert body["qa"]["question"] == "食堂晚餐窗口太少了，希望增加窗口。"
    assert body["qa"]["answer"] == "已协调增加晚餐窗口，请关注食堂公告。"
    assert body["qa"]["source_url"] == "https://example.invalid/consultations/220010"
    assert [event["seq"] for event in body["events"]] == [1, 2]
    assert [event["status_code"] for event in body["events"]] == ["submitted", "replied"]
    assert body["events"][0]["status_text"] == "已提交"
    assert body["events"][0]["content_label"] == "问题"
    assert body["events"][1]["unit_label"] == "回复单位"
    image = body["events"][1]["images"][0]
    assert image["original_name"] == "0-0.png"
    assert image["mime"] == "image/png"
    assert image["byte_size"] == len(PNG_BYTES)

    image_response = client.get(
        f"/api/v1/knowledge/qa/{qa_id}/images/{image['id']}", headers=student.headers
    )
    assert image_response.status_code == 200
    assert image_response.headers["content-type"] == "image/png"
    assert image_response.headers["content-disposition"] == "inline"
    assert image_response.content == PNG_BYTES

    missing_image = client.get(
        f"/api/v1/knowledge/qa/{qa_id}/images/999999", headers=student.headers
    )
    assert missing_image.status_code == 404
    assert missing_image.json()["error"]["code"] == "NOT_FOUND"


def test_qa_detail_and_image_require_login(client, student, tmp_path, monkeypatch):
    _import_fixture(tmp_path, monkeypatch, [make_record("220011")])
    listing = client.get("/api/v1/knowledge/qa", headers=student.headers).json()
    qa_id = listing["items"][0]["id"]

    assert client.get(f"/api/v1/knowledge/qa/{qa_id}").status_code == 401
    assert client.get(f"/api/v1/knowledge/qa/{qa_id}/images/1").status_code == 401


def test_unknown_qa_returns_not_found(client, student):
    response = client.get("/api/v1/knowledge/qa/999999", headers=student.headers)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_stats_summarizes_imported_corpus(client, student, tmp_path, monkeypatch):
    records = [
        make_record("220020", unit_name="后勤管理服务中心"),
        make_record("220021", unit_name="体育学院"),
        make_record(
            "220022",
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
    ]
    _import_fixture(tmp_path, monkeypatch, records)

    response = client.get("/api/v1/knowledge/stats", headers=student.headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["unit_count"] == 2
    assert body["image_count"] == 0
    assert body["status_counts"] == {"submitted": 1, "replied": 2, "closed": 0}
    assert body["earliest_asked_at"] == "2025-04-30T00:00:00Z"
    assert body["latest_asked_at"] == "2025-04-30T04:00:00Z"
    assert body["units"] == [
        {"unit_name": "体育学院", "count": 2},
        {"unit_name": "后勤管理服务中心", "count": 1},
    ]


def test_identity_unavailable_returns_503(client, student, fake_directory):
    fake_directory.fail = True
    response = client.get("/api/v1/knowledge/qa", headers=student.headers)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert response.json()["error"]["message"] == "账号服务暂不可用，请稍后重试"


def test_disabled_account_is_rejected(client, fake_directory, auth_headers_factory):
    user = fake_directory.add_user(role="student", is_active=False)
    response = client.get("/api/v1/knowledge/qa", headers=auth_headers_factory(user))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ACCOUNT_DISABLED"


def test_internal_paths_are_not_exposed(client, student):
    for path in ("/api/v1/knowledge/internal", "/api/v1/internal/users:batch", "/internal"):
        response = client.get(path, headers=student.headers)
        assert response.status_code == 404, path
