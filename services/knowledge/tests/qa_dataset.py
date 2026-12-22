"""Fictional Yijiantong-shaped fixtures for knowledge service tests (no real corpus data)."""

import base64
import hashlib
import json
from pathlib import Path

# A real 1x1 transparent PNG, used as fictional fixture data.
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_dataset(source_dir: Path, records: list[dict]) -> Path:
    source_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "meta": {
            "schema_version": 1,
            "source_name": "测试意见通",
            "record_count": len(records),
            "image_count": 0,
        },
        "records": records,
    }
    path = source_dir / "conversations.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def write_png(source_dir: Path, relative_path: str, data: bytes = PNG_BYTES) -> str:
    target = source_dir / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return sha256(data)


def make_record(
    consultation_id: str,
    *,
    unit_name: str = "后勤管理服务中心",
    nodes: list[dict] | None = None,
    collected_at: str = "2025-05-01T10:00:00+08:00",
) -> dict:
    if nodes is None:
        nodes = [
            {
                "status": "已提交",
                "content": "食堂晚餐窗口太少了，希望增加窗口。",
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
        "collected_at": collected_at,
        "consultation_id": consultation_id,
        "source_url": f"https://example.invalid/consultations/{consultation_id}",
        "timeline": nodes,
        "unit_name": unit_name,
    }
