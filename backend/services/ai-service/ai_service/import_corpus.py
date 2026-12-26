"""导入意见通问答语料到 ai schema 数据库（源文件 Git 忽略、不入仓库）。

用法（仓库根目录）::

    uv run --project backend/services/ai-service python -m ai_service.import_corpus \\
        --source data/private/yjt_dataset/conversations.json

物等地导入：以 ``consultation_id`` 为业务键幂等 upsert（重复导入行数不翻倍）；
生成 ``imported_consultations/events/images``（来源浏览）与 ``knowledge_documents``（检索）。

保留 F07 归档脚本的全部标志：``--dry-run``、``--limit N``、``--no-copy-images``、
``--embed/--no-embed``；结束打印 records/events/images/copied/missing_images/
hash_mismatch/bad_timestamps/skipped_records/unsupported_images 摘要。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ai_service.config import Settings, get_settings
from ai_service.db import SCHEMA, get_database

SHANGHAI = ZoneInfo("Asia/Shanghai")
logger = logging.getLogger(__name__)

STATUS_MAP = {
    "已提交": "submitted",
    "已回复": "replied",
    "已评价": "closed",
    "追问": "followup",
}
MIME_BY_EXTENSION = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif",
}
ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp", "image/gif"}

# ── 数据类（与归档 F07 一致）──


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
    knowledge_docs: int = 0
    embedded: int = 0


# ── 解析工具（原样来自 F07）──


def parse_source_timestamp(value: str | None) -> datetime | None:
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


def _safe_name(name: str) -> str:
    cleaned = "".join(c for c in Path(name).name if c.isprintable())
    cleaned = cleaned.replace("\\", "_").replace("/", "_").strip() or "image"
    return cleaned[:180]


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ── 记录规范化 ──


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
        for img in node.get("images") or []:
            local_path = _clean_text(img.get("local_path"))
            if not local_path:
                raise ValueError(f"{consultation_id}: 图片缺少 local_path")
            mime = _mime_for(_clean_text(img.get("content_type")), local_path)
            images.append(
                ImportedImage(
                    local_path=local_path, mime=mime or "",
                    declared_sha256=_clean_text(img.get("sha256")) or None,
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

    submitted = [e for e in events if e.status_code == "submitted" and e.content]
    if not submitted:
        raise ValueError(f"{consultation_id}: 缺少已提交的问题正文")
    question = submitted[0].content or ""
    replies = [e for e in events if e.status_code == "replied" and e.content]
    status = "closed" if any(e.status_code == "closed" for e in events) else (
        "replied" if replies else "submitted"
    )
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


# ── 图片处理 ──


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
        relative = f"ai/{qa.consultation_id}/{event.seq}-{index}-{_safe_name(image.source_name)}"
        if copy_images:
            target = upload_root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            stats.copied += 1
        rows.append({
            "storage_path": relative,
            "original_name": image.source_name,
            "mime": image.mime,
            "byte_size": len(data),
            "sha256": actual_sha,
        })
    return rows


# ── 写入 ──


def apply_record(
    db: Session,
    qa: ImportedQa,
    *,
    images_root: Path,
    upload_root: Path,
    copy_images: bool,
    stats: ImportStats,
) -> None:
    from ai_service.models import (
        ImportedConsultation, ImportedEvent as DbEvent, ImportedImage as DbImage,
    )

    # 覆盖式重导：先删已存在的主记录（级联删除子表）
    existing = db.scalar(
        select(ImportedConsultation).where(
            ImportedConsultation.consultation_id == qa.consultation_id
        )
    )
    if existing is not None:
        db.execute(
            delete(DbImage)
            .where(DbImage.imported_id == existing.id)
        )
        db.execute(
            delete(DbEvent)
            .where(DbEvent.imported_id == existing.id)
        )
        db.execute(
            delete(ImportedConsultation)
            .where(ImportedConsultation.id == existing.id)
        )
        db.flush()

    # 图片
    image_count = 0
    image_rows: list[tuple[ImportedEvent, dict]] = []
    for event in qa.events:
        rows = _import_images(
            qa, event, images_root=images_root, upload_root=upload_root,
            copy_images=copy_images, stats=stats,
        )
        image_count += len(rows)
        image_rows.extend((event, row) for row in rows)

    # 导入主记录
    row = ImportedConsultation(
        consultation_id=qa.consultation_id,
        unit_name=qa.unit_name,
        status=qa.status,
        question=qa.question,
        answer=qa.answer,
        asked_at=qa.asked_at,
        answered_at=qa.answered_at,
        source_url=qa.source_url,
        collected_at=qa.collected_at,
        event_count=len(qa.events),
        image_count=image_count,
    )
    db.add(row)
    db.flush()

    event_ids: dict[int, int] = {}
    for event in qa.events:
        ev = DbEvent(
            imported_id=row.id, seq=event.seq,
            status_code=event.status_code, status_text=event.status_text,
            occurred_at=event.occurred_at, unit_label=event.unit_label,
            unit_name=event.unit_name, content_label=event.content_label,
            content=event.content,
        )
        db.add(ev)
        db.flush()
        event_ids[event.seq] = ev.id
    for event, image in image_rows:
        db.add(DbImage(imported_id=row.id, event_id=event_ids[event.seq], **image))

    stats.records += 1
    stats.events += len(qa.events)


def _upsert_knowledge_document(db: Session, qa: ImportedQa) -> int:
    """从 ImportedQa 生成/更新一条 knowledge_documents 记录（conversation 类型）。"""

    from ai_service.models import KnowledgeDocument
    from ai_service.service import mask_sensitive_text

    # 构建索引文本：提问 + 追问（纳入索引，用户 2026-12-24 确认）+ 全部公开答复
    question_text = mask_sensitive_text(qa.question)
    reply_nodes = [e for e in qa.events if e.status_code == "replied" and e.content]
    followup_nodes = [e for e in qa.events if e.status_code == "followup" and e.content]

    reply_text_parts: list[str] = []
    for r in reply_nodes:
        prefix = f"【答复】"
        if r.occurred_at:
            prefix += f" [{r.occurred_at.strftime('%Y-%m-%d')}]"
        reply_text_parts.append(f"{prefix}\n{mask_sensitive_text(r.content)}")

    followup_text_parts: list[str] = []
    for f in followup_nodes:
        prefix = f"【追问】"
        if f.occurred_at:
            prefix += f" [{f.occurred_at.strftime('%Y-%m-%d')}]"
        followup_text_parts.append(f"{prefix}\n{mask_sensitive_text(f.content)}")

    index_text = "\n\n".join(
        [question_text] + followup_text_parts + reply_text_parts
    )

    title = (question_text or "").strip().replace("\n", " ")[:80]

    last_published = None
    if reply_nodes:
        timestamps = [r.occurred_at for r in reply_nodes if r.occurred_at]
        last_published = max(timestamps) if timestamps else None

    # 幂等 upsert：已存在同 consultation_id 的 imported_snapshot → 更新
    existing = db.scalars(
        select(KnowledgeDocument).where(
            KnowledgeDocument.source_type == "imported_snapshot",
            KnowledgeDocument.consultation_id == qa.consultation_id,
        )
    ).first()

    if existing is not None:
        existing.question_text = question_text
        existing.reply_text = "\n\n".join(mask_sensitive_text(r.content) for r in reply_nodes)
        existing.followup_text = "\n\n".join(mask_sensitive_text(f.content) for f in followup_nodes)
        existing.index_text = index_text
        existing.title = title
        existing.published_at = last_published or qa.answered_at
        existing.asked_at = qa.asked_at
        existing.source_url = qa.source_url
        existing.content_hash = _hash(index_text)
        existing.is_active = True
        return 0  # updated, not new

    doc = KnowledgeDocument(
        source_type="imported_snapshot",
        doc_type="conversation",
        consultation_id=qa.consultation_id,
        version=1,
        unit_name=qa.unit_name,
        title=title,
        question_text=question_text,
        reply_text="\n\n".join(mask_sensitive_text(r.content) for r in reply_nodes),
        followup_text="\n\n".join(mask_sensitive_text(f.content) for f in followup_nodes),
        index_text=index_text,
        asked_at=qa.asked_at,
        published_at=last_published or qa.answered_at,
        source_url=qa.source_url,
        content_hash=_hash(index_text),
        is_active=True,
    )
    db.add(doc)
    return 1


# ── 主流程 ──


def import_conversations(
    source: Path,
    *,
    images_root: Path | None = None,
    upload_root: Path | None = None,
    copy_images: bool = True,
    embed: bool = False,
    limit: int | None = None,
    dry_run: bool = False,
) -> ImportStats:
    payload = json.loads(source.read_text(encoding="utf-8"))
    records = payload.get("records")
    if not isinstance(records, list):
        raise ValueError("数据文件缺少 records 数组")
    if limit is not None:
        records = records[:limit]

    images_dir = (images_root or source.parent).resolve()
    settings = get_settings()
    upload_dir = (upload_root or Path(settings.upload_dir)).resolve()
    stats = ImportStats()

    if dry_run:
        for record in records:
            try:
                qa = normalize_record(record)
            except ValueError as exc:
                logger.info("跳过记录：%s", exc)
                stats.skipped_records += 1
                continue
            stats.records += 1
            stats.events += len(qa.events)
            stats.knowledge_docs += 1
            stats.images += sum(len(e.images) for e in qa.events)
            stats.copied += sum(
                1 for e in qa.events for img in e.images
                if img.mime in ALLOWED_MIME and (images_dir / img.local_path).is_file()
            )
        return stats

    db = get_database()
    with db.session_scope() as session:
        for record in records:
            try:
                qa = normalize_record(record)
            except ValueError as exc:
                logger.warning("跳过记录：%s", exc)
                stats.skipped_records += 1
                continue

            if any(e.occurred_at is None for e in qa.events):
                stats.bad_timestamps += 1

            apply_record(
                session, qa, images_root=images_dir, upload_root=upload_dir,
                copy_images=copy_images, stats=stats,
            )
            stats.knowledge_docs += _upsert_knowledge_document(session, qa)

    # 向量补齐
    if embed and not dry_run:
        try:
            from ai_service.model_relay import embed_texts_sync
            from ai_service.retrieval import embed_missing_documents

            def _batch_embed(texts: list[str]) -> list[list[float]]:
                return embed_texts_sync(settings, texts)

            with db.session_scope() as session:
                ok, fail = embed_missing_documents(
                    session,
                    batch_embedder=_batch_embed,
                    model_name=settings.llm_embedding_model,
                )
                stats.embedded = ok
            if fail:
                logger.warning("向量补齐：成功 %d 条，跳过（失败）%d 条", ok, fail)
        except ImportError:
            logger.warning("向量补齐需要模型令牌（AI_LLM_API_KEY），当前未配置")
        except Exception as exc:
            logger.warning("向量补齐失败：%s", exc)

    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="导入意见通问答语料到 ai 服务数据库")
    parser.add_argument("--source", required=True, help="conversations.json 路径")
    parser.add_argument("--images-root", help="图片根目录，默认与 source 同目录")
    parser.add_argument("--upload-dir", help="AI 服务图片落盘目录，默认取 AI_UPLOAD_DIR")
    parser.add_argument("--limit", type=int, help="只导入前 N 条（验证用）")
    parser.add_argument("--dry-run", action="store_true", help="只解析统计不写库")
    parser.add_argument(
        "--copy-images", action=argparse.BooleanOptionalAction, default=True,
        help="是否复制图片到 UPLOAD_DIR（默认复制）",
    )
    parser.add_argument(
        "--embed", action=argparse.BooleanOptionalAction, default=False,
        help="导入后对缺向量的文档补齐 embedding（需模型令牌）",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    try:
        stats = import_conversations(
            Path(args.source),
            images_root=Path(args.images_root) if args.images_root else None,
            upload_root=Path(args.upload_dir) if args.upload_dir else None,
            copy_images=args.copy_images,
            embed=args.embed,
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
