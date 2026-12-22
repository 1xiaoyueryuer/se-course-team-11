import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from knowledge_service.db import SessionLocal
from knowledge_service.import_data import (
    ImportStats,
    import_conversations,
    main,
    normalize_record,
    parse_collected_at,
    parse_source_timestamp,
)
from knowledge_service.models import KnowledgeQa, KnowledgeQaEvent, KnowledgeQaImage
from qa_dataset import PNG_BYTES, make_record, write_dataset, write_png


def test_parse_source_timestamp_converts_shanghai_to_utc():
    parsed = parse_source_timestamp("2025-04-30 12:00:00")
    assert parsed == datetime(2025, 4, 30, 4, 0, tzinfo=timezone.utc)
    assert parse_source_timestamp("") is None
    assert parse_source_timestamp("不是一个时间") is None


def test_parse_collected_at_requires_offset_or_defaults_to_shanghai():
    assert parse_collected_at("2025-05-01T10:00:00+08:00") == datetime(
        2025, 5, 1, 2, 0, tzinfo=timezone.utc
    )
    assert parse_collected_at("2025-05-01T10:00:00") == datetime(
        2025, 5, 1, 2, 0, tzinfo=timezone.utc
    )
    with pytest.raises(ValueError):
        parse_collected_at(None)


def test_normalize_record_maps_status_and_picks_first_reply():
    record = make_record(
        "210001",
        nodes=[
            {
                "status": "已提交",
                "content": "问题正文",
                "content_label": "问题",
                "occurred_at": "2025-04-30 08:01:00",
                "unit_label": "受理单位",
                "unit_name": "后勤管理服务中心",
                "images": [],
            },
            {
                "status": "追问",
                "content": "什么时候处理？",
                "content_label": "追问",
                "occurred_at": "2025-04-30 09:00:00",
                "unit_label": "提问人",
                "unit_name": "",
                "images": [],
            },
            {
                "status": "已回复",
                "content": "已经处理。",
                "content_label": "回复",
                "occurred_at": "2025-04-30 10:00:00",
                "unit_label": "回复单位",
                "unit_name": "后勤管理服务中心",
                "images": [],
            },
            {
                "status": "已评价",
                "content": "满意",
                "content_label": "评价",
                "occurred_at": "2025-05-01 10:00:00",
                "unit_label": "提问人",
                "unit_name": "",
                "images": [],
            },
        ],
    )
    qa = normalize_record(record)
    assert qa.question == "问题正文"
    assert qa.answer == "已经处理。"
    assert qa.status == "closed"
    assert qa.asked_at == datetime(2025, 4, 30, 0, 1, tzinfo=timezone.utc)
    assert qa.answered_at == datetime(2025, 4, 30, 2, 0, tzinfo=timezone.utc)
    assert [event.status_code for event in qa.events] == [
        "submitted",
        "followup",
        "replied",
        "closed",
    ]
    assert [event.seq for event in qa.events] == [1, 2, 3, 4]
    # Empty unit name on the follow-up falls back to the record-level unit.
    assert qa.events[1].unit_name == "后勤管理服务中心"


def test_normalize_record_rejects_unknown_status_and_missing_question():
    with pytest.raises(ValueError, match="210002"):
        normalize_record(
            make_record(
                "210002",
                nodes=[
                    {
                        "status": "已驳回",
                        "content": "x",
                        "content_label": "",
                        "occurred_at": "2025-04-30 08:01:00",
                        "unit_label": "",
                        "unit_name": "",
                        "images": [],
                    }
                ],
            )
        )
    with pytest.raises(ValueError, match="缺少已提交的问题正文"):
        normalize_record(make_record("210003", nodes=[]))


def test_import_writes_normalized_rows_and_copies_images(tmp_path):
    source_dir = tmp_path / "dataset"
    record = make_record("210004")
    checksum = write_png(source_dir, "images/210004/0-0.png")
    record["timeline"][1]["images"] = [
        {"local_path": "images/210004/0-0.png", "content_type": "image/png", "sha256": checksum}
    ]
    source = write_dataset(source_dir, [record])

    stats = import_conversations(source, upload_root=tmp_path / "upload")
    assert stats.records == 1
    assert stats.events == 2
    assert stats.images == 1
    assert stats.copied == 1
    assert stats.missing_images == 0
    assert stats.hash_mismatch == 0
    assert stats.bad_timestamps == 0
    assert stats.skipped_records == 0

    with SessionLocal() as db:
        qa = db.scalar(select(KnowledgeQa))
        assert qa.consultation_id == "210004"
        assert qa.unit_name == "后勤管理服务中心"
        assert qa.question.startswith("食堂晚餐窗口")
        assert qa.answer == "已协调增加晚餐窗口，请关注食堂公告。"
        assert qa.status == "replied"
        assert qa.asked_at == datetime(2025, 4, 30, 4, 0, tzinfo=timezone.utc)
        assert qa.answered_at == datetime(2025, 4, 30, 7, 30, tzinfo=timezone.utc)
        assert qa.event_count == 2
        assert qa.image_count == 1
        assert db.scalar(select(func.count(KnowledgeQaEvent.id))) == 2
        image = db.scalar(select(KnowledgeQaImage))
        assert image.mime == "image/png"
        assert image.sha256 == checksum
        assert image.byte_size == len(PNG_BYTES)
        stored = (tmp_path / "upload" / image.storage_path).read_bytes()
        assert stored == PNG_BYTES
        assert image.storage_path == "knowledge/210004/2-0-0-0.png"


def test_import_is_idempotent_on_consultation_id(tmp_path):
    source = write_dataset(tmp_path / "dataset", [make_record("210005")])
    first = import_conversations(source, upload_root=tmp_path / "upload")
    second = import_conversations(source, upload_root=tmp_path / "upload")
    assert first.records == second.records == 1
    with SessionLocal() as db:
        assert db.scalar(select(func.count(KnowledgeQa.id))) == 1
        assert db.scalar(select(func.count(KnowledgeQaEvent.id))) == 2
        assert db.scalar(select(func.count(KnowledgeQaImage.id))) == 0


def test_import_counts_missing_images_and_bad_timestamps(tmp_path):
    source_dir = tmp_path / "dataset"
    record = make_record("210006")
    record["timeline"][1]["images"] = [
        {"local_path": "images/210006/absent.png", "content_type": "image/png", "sha256": "0" * 64}
    ]
    record["timeline"][0]["occurred_at"] = "时间缺失"
    source = write_dataset(source_dir, [record])
    stats = import_conversations(source, upload_root=tmp_path / "upload")
    assert stats.missing_images == 1
    assert stats.bad_timestamps == 1
    with SessionLocal() as db:
        qa = db.scalar(select(KnowledgeQa))
        assert qa.asked_at is None
        assert qa.image_count == 0


def test_import_counts_hash_mismatch(tmp_path):
    source_dir = tmp_path / "dataset"
    record = make_record("210007")
    write_png(source_dir, "images/210007/0-0.png")
    record["timeline"][1]["images"] = [
        {
            "local_path": "images/210007/0-0.png",
            "content_type": "image/png",
            "sha256": "0" * 64,
        }
    ]
    source = write_dataset(source_dir, [record])
    stats = import_conversations(source, upload_root=tmp_path / "upload")
    assert stats.hash_mismatch == 1
    assert stats.copied == 1


def test_import_skips_records_with_unknown_status(tmp_path):
    source = write_dataset(
        tmp_path / "dataset",
        [
            make_record("210008"),
            make_record(
                "210009",
                nodes=[
                    {
                        "status": "已撤回",
                        "content": "x",
                        "content_label": "",
                        "occurred_at": "2025-04-30 08:01:00",
                        "unit_label": "",
                        "unit_name": "",
                        "images": [],
                    }
                ],
            ),
        ],
    )
    stats = import_conversations(source, upload_root=tmp_path / "upload")
    assert stats.records == 1
    assert stats.skipped_records == 1
    with SessionLocal() as db:
        assert db.scalar(select(func.count(KnowledgeQa.id))) == 1
        assert db.scalar(select(KnowledgeQa)).consultation_id == "210008"


def test_dry_run_writes_nothing(tmp_path):
    source = write_dataset(tmp_path / "dataset", [make_record("210010")])
    stats = import_conversations(source, upload_root=tmp_path / "upload", dry_run=True)
    assert stats.records == 1
    assert stats.copied == 0
    with SessionLocal() as db:
        assert db.scalar(select(func.count(KnowledgeQa.id))) == 0


def test_import_limit_only_reads_first_records(tmp_path):
    source = write_dataset(
        tmp_path / "dataset",
        [make_record("210011"), make_record("210012")],
    )
    stats = import_conversations(source, upload_root=tmp_path / "upload", limit=1)
    assert stats.records == 1
    with SessionLocal() as db:
        assert db.scalar(select(KnowledgeQa)).consultation_id == "210011"


def test_cli_reports_summary_json(tmp_path, capsys):
    source = write_dataset(tmp_path / "dataset", [make_record("210013")])
    code = main(
        [
            "--source",
            str(source),
            "--upload-dir",
            str(tmp_path / "upload"),
            "--limit",
            "1",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["records"] == 1
    assert payload["images"] == 0


def test_cli_fails_on_unreadable_source(tmp_path, capsys):
    code = main(["--source", str(tmp_path / "missing.json")])
    assert code == 1
    assert "导入失败" in capsys.readouterr().err
