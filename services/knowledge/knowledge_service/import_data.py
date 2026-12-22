"""Import Yijiantong conversations (data/private/yjt_dataset) into the knowledge database.

Run from the repository root::

    uv run --project services python -m knowledge_service.import_data \
        --source data/private/yjt_dataset/conversations.json

The raw corpus stays in the Git-ignored source directory. This command only
copies referenced images into the knowledge upload directory and writes the
normalized rows into ``se_course_knowledge``. It is idempotent: an existing
``consultation_id`` is replaced (question, events and images) in one transaction.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from knowledge_service.config import get_settings
from knowledge_service.db import SessionLocal
from knowledge_service.models import KnowledgeQa, KnowledgeQaEvent, KnowledgeQaImage

logger = logging.getLogger(__name__)

SHANGHAI = ZoneInfo("Asia/Shanghai")

STATUS_MAP = {
    "已提交": "submitted",
    "已回复": "replied",
    "已评价": "closed",
    "追问": "followup",
}

MIME_BY_EXTENSION = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp", "image/gif"}


@dataclass
class ImportedImage:
    local_path: str
    mime: str
    declared_sha256: str | None
    source_name: str


@dataclass
class ImportedEvent:
    seq: int
    status_code: str
    status_text: str
    occurred_at: datetime | None
    unit_label: str
    unit_name: str
    content_label: str
    content: str | None
    images: list[ImportedImage] = field(default_factory=list)


@dataclass
class ImportedQa:
    consultation_id: str
    unit_name: str
    question: str
    answer: str | None
    status: str
    asked_at: datetime | None
    answered_at: datetime | None
    source_url: str
    collected_at: datetime
    events: list[ImportedEvent]


@dataclass
class ImportStats:
    records: int = 0
    events: int = 0
    images: int = 0
    copied: int = 0
    missing_images: int = 0
    hash_mismatch: int = 0
    bad_timestamps: int = 0
    skipped_records: int = 0
    unsupported_images: int = 0


def parse_source_timestamp(value: str | None) -> datetime | None:
    """Parse 'YYYY-MM-DD HH:MM:SS' as Asia/Shanghai; return None when unparsable."""
    if not value:
        return None
    try:
        parsed = datetime.strptime(value.strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return parsed.replace(tzinfo=SHANGHAI).astimezone(timezone.utc)


def parse_collected_at(value: str | None) -> datetime:
    if not value:
        raise ValueError("collected_at 缺失")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=SHANGHAI)
    return parsed.astimezone(timezone.utc)


def _clean_text(value: object) -> str:
    return str(value).strip() if value is not None else ""


def _mime_for(declared: str, name: str) -> str | None:
    normalized = declared.split(";", 1)[0].strip().lower()
    if normalized in ALLOWED_MIME:
        return normalized
    return MIME_BY_EXTENSION.get(Path(name).suffix.lower())


def normalize_record(record: dict) -> ImportedQa:
    consultation_id = _clean_text(record.get("consultation_id"))
    if not consultation_id:
        raise ValueError("记录缺少 consultation_id")
    timeline = record.get("timeline") or []
    events: list[ImportedEvent] = []
    for seq, node in enumerate(timeline, start=1):
        status_text = _clean_text(node.get("status"))
        if status_text not in STATUS_MAP:
            raise ValueError(f"{consultation_id}: 未知时间线状态 {status_text!r}")
        images: list[ImportedImage] = []
        for image in node.get("images") or []:
            local_path = _clean_text(image.get("local_path"))
            if not local_path:
                raise ValueError(f"{consultation_id}: 图片缺少 local_path")
            mime = _mime_for(_clean_text(image.get("content_type")), local_path)
            if mime is None:
                images.append(
                    ImportedImage(
                        local_path=local_path,
                        mime="",
                        declared_sha256=_clean_text(image.get("sha256")) or None,
                        source_name=Path(local_path).name,
                    )
                )
                continue
            images.append(
                ImportedImage(
                    local_path=local_path,
                    mime=mime,
                    declared_sha256=_clean_text(image.get("sha256")) or None,
                    source_name=Path(local_path).name,
                )
            )
        events.append(
            ImportedEvent(
                seq=seq,
                status_code=STATUS_MAP[status_text],
                status_text=status_text,
                occurred_at=parse_source_timestamp(node.get("occurred_at")),
                unit_label=_clean_text(node.get("unit_label")),
                unit_name=_clean_text(node.get("unit_name")) or _clean_text(record.get("unit_name")),
                content_label=_clean_text(node.get("content_label")),
                content=_clean_text(node.get("content")) or None,
                images=images,
            )
        )

    submitted = [
        event for event in events if event.status_code == "submitted" and event.content
    ]
    if not submitted:
        raise ValueError(f"{consultation_id}: 缺少已提交的问题正文")
    question = submitted[0].content or ""
    replies = [event for event in events if event.status_code == "replied" and event.content]
    if any(event.status_code == "closed" for event in events):
        status = "closed"
    elif replies:
        status = "replied"
    else:
        status = "submitted"
    return ImportedQa(
        consultation_id=consultation_id,
        unit_name=_clean_text(record.get("unit_name")),
        question=question,
        answer=replies[0].content if replies else None,
        status=status,
        asked_at=submitted[0].occurred_at,
        answered_at=replies[0].occurred_at if replies else None,
        source_url=_clean_text(record.get("source_url")),
        collected_at=parse_collected_at(record.get("collected_at")),
        events=events,
    )


def _safe_name(name: str) -> str:
    cleaned = "".join(character for character in Path(name).name if character.isprintable())
    cleaned = cleaned.replace("\\", "_").replace("/", "_").strip() or "image"
    return cleaned[:180]


def _import_images(
    qa: ImportedQa,
    event: ImportedEvent,
    *,
    images_root: Path,
    upload_root: Path,
    copy_images: bool,
    stats: ImportStats,
) -> list[dict]:
    rows: list[dict] = []
    for index, image in enumerate(event.images):
        stats.images += 1
        if image.mime not in ALLOWED_MIME:
            stats.unsupported_images += 1
            continue
        source = (images_root / image.local_path).resolve()
        if not source.is_file():
            stats.missing_images += 1
            continue
        data = source.read_bytes()
        actual_sha = hashlib.sha256(data).hexdigest()
        if image.declared_sha256 and image.declared_sha256.lower() != actual_sha:
            stats.hash_mismatch += 1
        relative = f"knowledge/{qa.consultation_id}/{event.seq}-{index}-{_safe_name(image.source_name)}"
        if copy_images:
            target = upload_root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            stats.copied += 1
        rows.append(
            {
                "storage_path": relative,
                "original_name": image.source_name,
                "mime": image.mime,
                "byte_size": len(data),
                "sha256": actual_sha,
            }
        )
    return rows


def apply_record(
    db: Session,
    qa: ImportedQa,
    *,
    images_root: Path,
    upload_root: Path,
    copy_images: bool,
    stats: ImportStats,
) -> None:
    existing = db.scalar(
        select(KnowledgeQa).where(KnowledgeQa.consultation_id == qa.consultation_id)
    )
    if existing is not None:
        # 覆盖式重导：先删子表再删主表。主表用 Core DELETE，避免 ORM 级联
        # 对已经删掉的子行再发一次 DELETE（那会触发 confirm_deleted_rows 告警）。
        db.execute(delete(KnowledgeQaImage).where(KnowledgeQaImage.qa_id == existing.id))
        db.execute(delete(KnowledgeQaEvent).where(KnowledgeQaEvent.qa_id == existing.id))
        db.execute(delete(KnowledgeQa).where(KnowledgeQa.id == existing.id))
        db.flush()

    image_count = 0
    image_rows: list[tuple[ImportedEvent, dict]] = []
    for event in qa.events:
        rows = _import_images(
            qa,
            event,
            images_root=images_root,
            upload_root=upload_root,
            copy_images=copy_images,
            stats=stats,
        )
        image_count += len(rows)
        image_rows.extend((event, row) for row in rows)

    row = KnowledgeQa(
        consultation_id=qa.consultation_id,
        unit_name=qa.unit_name,
        question=qa.question,
        answer=qa.answer,
        status=qa.status,
        asked_at=qa.asked_at,
        answered_at=qa.answered_at,
        source_url=qa.source_url,
        collected_at=qa.collected_at,
        event_count=len(qa.events),
        image_count=image_count,
    )
    db.add(row)
    db.flush()

    event_ids: dict[int, KnowledgeQaEvent] = {}
    for event in qa.events:
        event_row = KnowledgeQaEvent(
            qa_id=row.id,
            seq=event.seq,
            status_code=event.status_code,
            status_text=event.status_text,
            occurred_at=event.occurred_at,
            unit_label=event.unit_label,
            unit_name=event.unit_name,
            content_label=event.content_label,
            content=event.content,
        )
        db.add(event_row)
        db.flush()
        event_ids[event.seq] = event_row
    for event, image in image_rows:
        db.add(
            KnowledgeQaImage(
                qa_id=row.id,
                event_id=event_ids[event.seq].id,
                **image,
            )
        )
    stats.records += 1
    stats.events += len(qa.events)


def import_conversations(
    source: Path,
    *,
    images_root: Path | None = None,
    upload_root: Path | None = None,
    copy_images: bool = True,
    limit: int | None = None,
    dry_run: bool = False,
    session_factory=SessionLocal,
) -> ImportStats:
    payload = json.loads(Path(source).read_text(encoding="utf-8"))
    records = payload.get("records")
    if not isinstance(records, list):
        raise ValueError("数据文件缺少 records 数组")
    if limit is not None:
        records = records[:limit]
    images_dir = (images_root or Path(source).parent).resolve()
    upload_dir = (upload_root or Path(get_settings().upload_dir)).resolve()
    stats = ImportStats()
    with session_factory() as db:
        for record in records:
            try:
                qa = normalize_record(record)
            except ValueError as exc:
                logger.warning("跳过记录：%s", exc)
                stats.skipped_records += 1
                continue
            if any(event.occurred_at is None for event in qa.events):
                stats.bad_timestamps += 1
            if dry_run:
                stats.records += 1
                stats.events += len(qa.events)
                stats.images += sum(len(event.images) for event in qa.events)
                stats.copied += sum(
                    1
                    for event in qa.events
                    for image in event.images
                    if image.mime in ALLOWED_MIME
                    and (images_dir / image.local_path).is_file()
                )
                continue
            apply_record(
                db,
                qa,
                images_root=images_dir,
                upload_root=upload_dir,
                copy_images=copy_images,
                stats=stats,
            )
            db.commit()
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="导入意见通问答语料到 knowledge 服务数据库")
    parser.add_argument("--source", required=True, help="conversations.json 路径（Git 忽略的私有目录）")
    parser.add_argument("--images-root", help="图片根目录，默认与 source 同目录")
    parser.add_argument("--upload-dir", help="knowledge 服务 UPLOAD_DIR，默认取配置")
    parser.add_argument("--limit", type=int, help="只导入前 N 条（抽样验证用）")
    parser.add_argument("--dry-run", action="store_true", help="只解析统计，不写库不复制图片")
    parser.add_argument(
        "--copy-images",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="是否复制图片到 UPLOAD_DIR（默认复制）",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        stats = import_conversations(
            Path(args.source),
            images_root=Path(args.images_root) if args.images_root else None,
            upload_root=Path(args.upload_dir) if args.upload_dir else None,
            copy_images=args.copy_images,
            limit=args.limit,
            dry_run=args.dry_run,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"导入失败：{exc}", file=sys.stderr)
        return 1
    print(json.dumps(asdict(stats), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
