"""咨询状态机、公开版本与可见性规则的唯一实现。

设计要点：

- 只有本模块可以改咨询的 ``status``／``claimed_by``／``final_reply``（F04 的状态机）；
- 正文（``content``）与公开版本（``public_content``）分离，打码审批只替换公开版本；
- 每个写动作在同一事务里写 ``timeline_events`` 与 ``outbox_events``，事件载荷不含电话；
- 响应视图在本模块按白名单构造，不把 ORM 对象直接返回，避免电话／学号泄漏；
- 阶段期限由 directory 的工作日历与时限版本计算，取不到时返回 503 而不是静默留空。
"""

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from consultation_service import models, sensitive
from consultation_service.config import get_settings
from se_course_common.errors import AppError, ErrorCode
from se_course_common.internal import InternalClient
from se_course_common.pagination import PageParams, build_page
from se_course_common.request_context import get_request_id
from se_course_common.security import CurrentUser

PENDING = "pending"
PROCESSING = "processing"
SUPERVISING = "supervising"
CLOSED = "closed"
CANCELLED = "cancelled"
BEIJING = timezone(timedelta(hours=8))

# 学生可见的事件在无法给出 public_body 时用固定文案，避免把内部说明带出去。
STUDENT_EVENT_TEXT = {
    "created": "咨询已提交",
    "claimed": "咨询已被受理",
    "assigned": "咨询已分派给办理单位",
    "reassigned": "咨询已改派",
    "transferred": "经办人已变更",
    "supplement_request": "办理单位请求补充材料",
    "final_reply": "已给出最终答复",
    "reply_withdrawn": "最终答复已撤回，重新办理中",
    "closed": "咨询已办结",
    "resolved_confirmed": "已确认问题解决",
    "cancelled": "咨询已取消",
    "voided": "咨询已作废",
    "evaluation": "已提交评价",
    "evaluation_follow_up": "已提交追评",
    "rectification": "已提交整改说明",
    "privacy_decided": "隐私处理申请已审批",
    "privacy_withdrawn": "隐私处理申请已撤回",
}
EVALUATION_KIND_INITIAL = "initial"
EVALUATION_KIND_FOLLOW_UP = "follow_up"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_at(value: datetime | None) -> datetime:
    """统一内部时间参数：无时区按 UTC；所有判定再换算成北京时间日期。"""

    value = value or _now()
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _beijing_date(value: datetime) -> date:
    return value.astimezone(BEIJING).date()


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _set_public_content(consultation: models.Consultation, content: str) -> None:
    """正文变化时同步公开版本；已打码的咨询保留打码后的公开版本。"""

    consultation.content = content
    if consultation.redacted_at is None:
        consultation.public_content = content


def _bump(consultation: models.Consultation) -> None:
    consultation.row_version = consultation.row_version + 1
    consultation.updated_at = _now()


def _check_expected(consultation: models.Consultation, expected: int | None) -> None:
    if expected is not None and expected != consultation.row_version:
        raise AppError(
            ErrorCode.CONFLICT,
            f"内容已被其他操作更新（当前版本 {consultation.row_version}），请刷新后重试",
        )


def _event(
    session: Session,
    *,
    consultation: models.Consultation,
    event_type: str,
    actor: CurrentUser | None,
    body: str | None = None,
    public_body: str | None = None,
    reason: str | None = None,
    visibility: str = "internal",
    payload: dict[str, Any] | None = None,
) -> models.TimelineEvent:
    event = models.TimelineEvent(
        consultation_id=consultation.id,
        event_type=event_type,
        actor_id=actor.id if actor else None,
        actor_role=actor.role if actor else None,
        actor_unit_id=actor.unit_id if actor else None,
        body=body,
        public_body=public_body,
        reason=reason,
        visibility=visibility,
        payload=payload or {},
        request_id=get_request_id(),
    )
    session.add(event)
    return event


def _outbox(
    session: Session,
    *,
    event_type: str,
    consultation: models.Consultation,
    payload: dict[str, Any] | None = None,
) -> None:
    session.add(
        models.OutboxEvent(
            event_type=event_type,
            aggregate_id=consultation.id,
            payload={
                "consultation_id": consultation.id,
                "type": consultation.type,
                "topic_id": consultation.topic_id,
                "unit_id": consultation.unit_id,
                "status": consultation.status,
                "visibility": consultation.visibility,
                "row_version": consultation.row_version,
                # notification 需要收件人和办结周期；均为内部数字 ID／时间，不含学号与电话。
                "student_id": consultation.student_id,
                "closed_at": _iso(consultation.closed_at),
                **(payload or {}),
            },
        )
    )


def _is_public(consultation: models.Consultation) -> bool:
    return consultation.status == CLOSED and consultation.visibility == "public"


def _public_rectification_texts(session: Session, consultation_id: int) -> list[str]:
    """已办结公开咨询中允许进入公开详情与 AI 语料的整改说明。"""

    rows = session.scalars(
        select(models.TimelineEvent)
        .where(
            models.TimelineEvent.consultation_id == consultation_id,
            models.TimelineEvent.event_type == "rectification",
            models.TimelineEvent.visibility == "public",
            models.TimelineEvent.public_body.is_not(None),
        )
        .order_by(models.TimelineEvent.id)
    )
    return [row.public_body for row in rows if row.public_body]


def _public_reply_text(session: Session, consultation: models.Consultation) -> str:
    """公开答复＋公开整改说明，供公开投影与 AI 索引使用。"""

    parts = [consultation.final_reply or ""]
    parts.extend(_public_rectification_texts(session, consultation.id))
    return "\n\n".join(p for p in parts if p)


def _publication_changed(
    session: Session,
    consultation: models.Consultation,
    *,
    payload: dict[str, Any] | None = None,
) -> None:
    """统一发出公开版本变更事件；AI 索引消费者据此 upsert 或失效。"""

    # 会话 autoflush=False：先落盘刚写入的事件／整改，投影才能读到最新公开文本。
    session.flush()
    public = _is_public(consultation)
    _outbox(
        session,
        event_type="consultation.publication.changed.v1",
        consultation=consultation,
        payload={
            "action": "upsert" if public else "invalidate",
            "public_question": consultation.public_content if public else "",
            "public_reply": _public_reply_text(session, consultation) if public else "",
            "unit_name": consultation.unit_name,
            "indexed_at": _iso(_now()),
            **(payload or {}),
        },
    )


def _privacy_notification(
    session: Session,
    consultation: models.Consultation,
    *,
    reason: str,
    decision: str,
    finding_id: int | None = None,
) -> None:
    """管理员确认遮挡／转受限后，至少通知提问人审批结果与原因。"""

    _outbox(
        session,
        event_type="consultation.privacy_decided.v1",
        consultation=consultation,
        payload={
            # 与人工隐私申请的 request_id（整数）区分命名空间，避免通知去重键冲突。
            "request_id": f"public-privacy-{finding_id or 'x'}-{consultation.row_version}",
            "request_type": "redact" if decision != "restrict" else "restrict",
            "decision_status": "approved" if decision != "ignore" else "rejected",
            "requester_id": consultation.student_id,
            "requester_role": "student",
            "decision": decision,
            "reason": reason,
        },
    )


# ---------------------------------------------------------------- 敏感信息自动识别（FR-21 前半）


def _supersede_pending_findings(
    session: Session,
    consultation_id: int,
    *,
    source_type: str,
    source_id: int | None,
    reason: str,
) -> None:
    query = select(models.SensitiveFinding).where(
        models.SensitiveFinding.consultation_id == consultation_id,
        models.SensitiveFinding.source_type == source_type,
        models.SensitiveFinding.status == "pending",
    )
    if source_id is None:
        query = query.where(models.SensitiveFinding.source_id.is_(None))
    else:
        query = query.where(models.SensitiveFinding.source_id == source_id)
    for row in session.scalars(query).all():
        row.status = "superseded"
        row.resolved_at = _now()
        row.resolution_reason = reason


def _supersede_consultation_findings(
    session: Session,
    consultation_id: int,
    *,
    reason: str,
    source_type: str | None = None,
    exclude_id: int | None = None,
) -> None:
    query = select(models.SensitiveFinding).where(
        models.SensitiveFinding.consultation_id == consultation_id,
        models.SensitiveFinding.status == "pending",
    )
    if source_type is not None:
        query = query.where(models.SensitiveFinding.source_type == source_type)
    if exclude_id is not None:
        query = query.where(models.SensitiveFinding.id != exclude_id)
    for row in session.scalars(query).all():
        row.status = "superseded"
        row.resolved_at = _now()
        row.resolution_reason = reason


def _scan_public_text(
    session: Session,
    consultation: models.Consultation,
    *,
    source_type: str,
    source_id: int | None,
    text: str | None,
) -> models.SensitiveFinding | None:
    """扫描一段即将公开的文本并生成管理员待确认提示；绝不修改原文本或阻止写入。"""

    _supersede_pending_findings(
        session,
        consultation.id,
        source_type=source_type,
        source_id=source_id,
        reason="内容已更新，旧提示不再适用",
    )
    matches = sensitive.detect_sensitive(text)
    if not matches:
        return None
    finding = models.SensitiveFinding(
        consultation_id=consultation.id,
        source_type=source_type,
        source_id=source_id,
        source_version=consultation.row_version,
        matches=matches,
        status="pending",
    )
    session.add(finding)
    return finding


def _finding_source_texts(
    session: Session, consultation: models.Consultation, row: models.SensitiveFinding
) -> tuple[str, str, str]:
    """返回（来源标签，当前公开文本，内部原始文本）。"""

    def _event_texts(event: models.TimelineEvent | None, label: str) -> tuple[str, str, str]:
        if event is None:
            return label, "", ""
        return label, event.public_body or "", event.body or ""

    if row.source_type == "public_content":
        return "正文", consultation.public_content or "", consultation.content or ""
    if row.source_type == "final_reply":
        event = session.get(models.TimelineEvent, row.source_id) if row.source_id else None
        if event is None and row.source_id:
            event = session.scalars(
                select(models.TimelineEvent)
                .where(
                    models.TimelineEvent.consultation_id == consultation.id,
                    models.TimelineEvent.event_type == "final_reply",
                )
                .order_by(models.TimelineEvent.id.desc())
            ).first()
        return (
            "最终答复",
            consultation.final_reply or "",
            (event.body if event is not None else None) or consultation.final_reply or "",
        )
    event = session.get(models.TimelineEvent, row.source_id) if row.source_id else None
    labels = {
        "message": "追加内容",
        "progress": "阶段进展",
        "rectification": "整改说明",
        "contact_record": "联系记录",
        "evaluation": "评价",
        "evaluation_follow_up": "追评",
    }
    label = labels.get(event.event_type if event is not None else "", "时间线内容")
    return _event_texts(event, label)


def _suggest_redacted_text(public_text: str, matches: list[dict[str, Any]]) -> str:
    """根据命中区间把敏感片段替换为遮挡后的片段，供管理员确认打码时编辑。"""

    if not public_text or not matches:
        return public_text
    spans: list[tuple[int, int, str]] = []
    for match in matches:
        try:
            start = int(match["start"])
            end = int(match["end"])
            snippet = str(match["snippet"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= start < end <= len(public_text):
            spans.append((start, end, snippet))
    text = public_text
    for start, end, snippet in sorted(spans, key=lambda item: item[0], reverse=True):
        text = text[:start] + snippet + text[end:]
    return text


def _finding_view(session: Session, row: models.SensitiveFinding) -> dict[str, Any]:
    consultation = session.get(models.Consultation, row.consultation_id)
    source_label = "内容"
    public_text = ""
    original_text = ""
    if consultation is not None:
        source_label, public_text, original_text = _finding_source_texts(session, consultation, row)
    matches = row.matches or []
    data: dict[str, Any] = {
        "id": row.id,
        "consultation_id": row.consultation_id,
        "source_type": row.source_type,
        "source_id": row.source_id,
        "source_label": source_label,
        "source_version": row.source_version,
        # 位置与原始匹配值只留在库内用于生成建议文本；对外只返回类型与遮挡片段。
        "matches": [
            {
                "type": match.get("type"),
                "label": match.get("label"),
                "snippet": match.get("snippet"),
            }
            for match in matches
        ],
        "status": row.status,
        "resolution_action": row.resolution_action,
        "resolution_reason": row.resolution_reason,
        "resolved_by": row.resolved_by,
        "resolved_at": _iso(row.resolved_at),
        "created_at": _iso(row.created_at),
        "public_text": public_text,
        "original_text": original_text,
        "suggested_redacted_text": _suggest_redacted_text(public_text, matches),
        "consultation": None,
    }
    if consultation is not None:
        data["consultation"] = {
            "id": consultation.id,
            "type": consultation.type,
            "topic_name": consultation.topic_name,
            "unit_name": consultation.unit_name,
            "visibility": consultation.visibility,
            "status": consultation.status,
            "closed_at": _iso(consultation.closed_at),
            "row_version": consultation.row_version,
        }
    return data


def _consultation_or_404(
    session: Session, consultation_id: int, *, for_update: bool = False
) -> models.Consultation:
    query = select(models.Consultation).where(models.Consultation.id == consultation_id)
    if for_update:
        query = query.with_for_update()
    consultation = session.scalars(query).one_or_none()
    if consultation is None:
        raise AppError(ErrorCode.NOT_FOUND, "咨询不存在")
    return consultation


def _load_for_actor(
    session: Session, consultation_id: int, actor: CurrentUser, *, for_update: bool = False
) -> models.Consultation:
    """按对象归属加载：无权查看时按“不存在”处理，不泄露存在性。"""

    consultation = _consultation_or_404(session, consultation_id, for_update=for_update)
    if actor.role == "admin":
        return consultation
    if actor.role == "student":
        if consultation.student_id != actor.id:
            raise AppError(ErrorCode.NOT_FOUND, "咨询不存在")
        return consultation
    if actor.role == "staff" and actor.unit_id == consultation.unit_id:
        return consultation
    raise AppError(ErrorCode.NOT_FOUND, "咨询不存在")


def _require_handler(consultation: models.Consultation, actor: CurrentUser) -> None:
    if actor.role == "admin":
        return
    if consultation.claimed_by != actor.id:
        raise AppError(ErrorCode.FORBIDDEN, "只有当前经办人可以执行该操作")


def _require_open_for_handling(consultation: models.Consultation) -> None:
    if consultation.status not in (PROCESSING, SUPERVISING):
        raise AppError(ErrorCode.CONFLICT, "当前状态不允许该办理操作")


# ---------------------------------------------------------------- 目录与身份


def _topic_or_404(directory: InternalClient, topic_id: int) -> dict:
    data = directory.request("GET", f"/internal/topics/{topic_id}", expected_status=(200, 404))
    # 投影的合法响应含 ``code``（主题编码），不能用 ``code`` 判断是否为错误信封。
    if not isinstance(data, dict) or "topic_id" not in data or not data.get("is_active"):
        raise AppError(ErrorCode.NOT_FOUND, "主题不存在或已停用")
    return data


def _unit_or_404(directory: InternalClient, unit_id: int) -> dict:
    data = directory.request("GET", f"/internal/units/{unit_id}", expected_status=(200, 404))
    if not isinstance(data, dict) or "unit_id" not in data or not data.get("is_active"):
        raise AppError(ErrorCode.NOT_FOUND, "单位不存在或已停用")
    return data


def _require_topic_unit(directory: InternalClient, topic_id: int, unit_id: int) -> None:
    """提交时校验主题与受理单位存在启用关联（关联由管理员在目录端维护）。"""

    data = directory.request(
        "GET",
        f"/internal/topic-units/{topic_id}/{unit_id}",
        expected_status=(200, 404),
    )
    if (
        not isinstance(data, dict)
        or data.get("topic_id") != topic_id
        or data.get("unit_id") != unit_id
        or not data.get("associated")
        or not data.get("is_active")
    ):
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "所选受理单位不接收该主题的咨询，请选择该主题可受理的单位",
            field_errors={"unit_id": "该单位与所选主题没有启用关联"},
        )


def _student_identity(identity: InternalClient, student_id: int) -> dict | None:
    data = identity.request(
        "GET", f"/internal/users/{student_id}/projection", expected_status=(200, 404)
    )
    if not isinstance(data, dict) or "user_id" not in data:
        return None
    return data


def _student_phone(identity: InternalClient, student_id: int) -> str | None:
    data = identity.request("GET", f"/internal/users/{student_id}/phone", expected_status=(200, 404))
    if not isinstance(data, dict) or "user_id" not in data:
        return None
    return data.get("phone")


def _privacy_requester_name(
    identity: InternalClient | None, user_id: int
) -> str | None:
    if identity is None:
        return None
    try:
        data = _student_identity(identity, user_id)
    except AppError:
        return None
    return data.get("display_name") if data else None


def _privacy_requester_names(
    identity: InternalClient | None, user_ids: list[int]
) -> dict[int, str]:
    """批量读取申请人姓名投影；身份服务不可用时名称留空，不阻断申请列表。"""

    if identity is None or not user_ids:
        return {}
    unique = list(dict.fromkeys(user_ids))
    try:
        data = identity.get_json(
            "/internal/users/projections",
            params={"ids": ",".join(str(user_id) for user_id in unique)},
        )
    except AppError:
        return {}
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return {}
    names: dict[int, str] = {}
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("user_id"), int):
            name = item.get("display_name")
            if isinstance(name, str) and name:
                names[item["user_id"]] = name
    return names


def compute_stage_due(directory: InternalClient, *, start: date) -> tuple[date, int]:
    """按目录的工作日历与当前时限版本算阶段到期日与规则版本。

    到期日是允许办理的最后一个工作日：从开始日的下一个工作日开始数满 ``workdays`` 天。
    超时判定使用北京时间，严格晚于该日期才算已超时。
    """

    settings = directory.get_json("/internal/deadline-settings")
    try:
        current = settings["current"]
        workdays = int(current["workdays"])
        rule_version = int(current["version"])
    except (KeyError, TypeError, ValueError) as error:  # pragma: no cover - 依赖契约被破坏
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "答复时限设置不可用") from error
    window = directory.get_json(
        "/internal/calendar",
        params={
            "start": start.isoformat(),
            "end": (start + timedelta(days=90)).isoformat(),
        },
    )
    remaining = workdays
    for day in window.get("days", []):
        day_date = date.fromisoformat(day["date"])
        if day_date <= start:
            continue
        if day["is_workday"]:
            remaining -= 1
            if remaining <= 0:
                return day_date, rule_version
    raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "工作日历不足以计算答复期限")


def _start_stage(
    consultation: models.Consultation,
    directory: InternalClient,
    *,
    at: datetime | None = None,
) -> None:
    """开始（首次）或重启（已有计时）一个办理阶段，并保存当时规则版本。"""

    started_at = at or _now()
    due_at, rule_version = compute_stage_due(
        directory, start=_beijing_date(started_at)
    )
    consultation.stage_no = (consultation.stage_no or 0) + 1
    consultation.stage_started_at = started_at
    consultation.stage_due_at = due_at
    consultation.stage_rule_version = rule_version


def _resolve_supervisions(
    session: Session, consultation_id: int, *, at: datetime | None = None
) -> None:
    """有效进展、答复或结束时关闭尚未结束的督办记录。"""

    rows = session.scalars(
        select(models.Supervision)
        .where(
            models.Supervision.consultation_id == consultation_id,
            models.Supervision.status == "open",
        )
        .with_for_update()
    )
    resolved_at = at or _now()
    for row in rows:
        row.status = "resolved"
        row.resolved_at = resolved_at


# ---------------------------------------------------------------- 附件


def _verify_image_bytes(content: bytes, content_type: str) -> None:
    """校验实际文件头与声明类型一致（QN-05，防止伪造 MIME 上传任意内容）。"""

    if content_type == "image/png":
        valid = content.startswith(b"\x89PNG\r\n\x1a\n")
    elif content_type == "image/jpeg":
        valid = content.startswith(b"\xff\xd8\xff")
    else:
        valid = False
    if not valid:
        raise AppError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, "图片内容与声明格式不一致")


def store_upload(
    *,
    session: Session,
    uploader_id: int,
    filename: str | None,
    content_type: str,
    content: bytes,
) -> models.Attachment:
    from consultation_service import storage

    if content_type not in storage.ALLOWED_MIME:
        raise AppError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, "只支持 jpg 与 png 图片")
    settings = get_settings()
    if len(content) > settings.max_image_bytes:
        raise AppError(
            ErrorCode.PAYLOAD_TOO_LARGE,
            f"单张图片不能超过 {settings.max_image_bytes // 1024 // 1024} MB（原图过大请先压缩）",
        )
    _verify_image_bytes(content, content_type)
    key = storage.new_key(content_type)
    storage.save_image(key, content)
    attachment = models.Attachment(
        uploader_id=uploader_id,
        original_name=(filename or "")[:255] or None,
        storage_key=key,
        mime=content_type,
        size_bytes=len(content),
    )
    session.add(attachment)
    session.flush()
    return attachment


def _attach_images(
    session: Session,
    *,
    consultation: models.Consultation,
    uploader_id: int,
    image_ids: list[int],
) -> list[models.Attachment]:
    settings = get_settings()
    unique_ids = list(dict.fromkeys(image_ids))
    if len(unique_ids) > settings.max_images_per_consultation:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            f"最多上传 {settings.max_images_per_consultation} 张图片",
            field_errors={"image_ids": "图片数量超出上限"},
        )
    if not unique_ids:
        return []
    rows = list(
        session.scalars(
            select(models.Attachment)
            .where(models.Attachment.id.in_(unique_ids))
            .order_by(models.Attachment.id)
        )
    )
    if len(rows) != len(unique_ids):
        raise AppError(
            ErrorCode.VALIDATION_FAILED, "图片不存在", field_errors={"image_ids": "图片不存在"}
        )
    for row in rows:
        if row.uploader_id != uploader_id:
            raise AppError(ErrorCode.FORBIDDEN, "只能使用自己上传的图片")
        if row.consultation_id is not None and row.consultation_id != consultation.id:
            raise AppError(
                ErrorCode.VALIDATION_FAILED,
                "图片已被其他咨询使用",
                field_errors={"image_ids": "图片已被其他咨询使用"},
            )
    already = {row.id for row in _attachments(session, consultation.id)}
    total = len(already | set(unique_ids))
    if total > settings.max_images_per_consultation:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            f"最多上传 {settings.max_images_per_consultation} 张图片",
            field_errors={"image_ids": "图片数量超出上限"},
        )
    for index, row in enumerate(rows):
        row.consultation_id = consultation.id
        row.sort_order = index
        row.removed_at = None
    session.flush()
    return rows


def _replace_images(
    session: Session,
    *,
    consultation: models.Consultation,
    uploader_id: int,
    image_ids: list[int],
) -> None:
    keep = set(image_ids)
    for row in _attachments(session, consultation.id):
        if row.id not in keep:
            row.removed_at = _now()
    _attach_images(
        session,
        consultation=consultation,
        uploader_id=uploader_id,
        image_ids=image_ids,
    )


def _attachments(session: Session, consultation_id: int) -> list[models.Attachment]:
    return list(
        session.scalars(
            select(models.Attachment)
            .where(
                models.Attachment.consultation_id == consultation_id,
                models.Attachment.removed_at.is_(None),
            )
            .order_by(models.Attachment.sort_order, models.Attachment.id)
        )
    )


def _image_view(
    rows: list[models.Attachment],
    *,
    public: bool = False,
    include_redaction: bool = False,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for row in rows:
        has_public = row.public_storage_key is not None
        if public:
            key = row.public_storage_key if has_public else row.storage_key
            mime = (row.public_mime or row.mime) if has_public else row.mime
            size = (
                row.public_size_bytes
                if has_public and row.public_size_bytes is not None
                else row.size_bytes
            )
        else:
            key = row.storage_key
            mime = row.mime
            size = row.size_bytes
        item: dict[str, Any] = {
            "image_id": row.id,
            "mime": mime,
            "size_bytes": size,
            "url": f"/api/v1/images/{key}",
        }
        if public or include_redaction:
            item["redacted"] = row.redacted_at is not None
        if include_redaction and not public:
            item["public_url"] = (
                f"/api/v1/images/{row.public_storage_key}" if row.public_storage_key else None
            )
        items.append(item)
    return items


def _admin_image_view(rows: list[models.Attachment]) -> list[dict[str, Any]]:
    return [
        {
            "image_id": row.id,
            "mime": row.mime,
            "size_bytes": row.size_bytes,
            "url": f"/api/v1/images/{row.storage_key}",
            "public_url": (
                f"/api/v1/images/{row.public_storage_key}" if row.public_storage_key else None
            ),
            "redacted": row.redacted_at is not None,
            "redacted_at": _iso(row.redacted_at),
            "redacted_by": row.redacted_by,
            "redaction_reason": row.redaction_reason,
        }
        for row in rows
    ]


def _can_view_original(consultation: models.Consultation, actor: CurrentUser) -> bool:
    """原图只允许提问学生本人、目标单位经办人与学校管理员查看。"""

    if actor.role == "admin":
        return True
    if actor.role == "student":
        return consultation.student_id == actor.id
    if actor.role == "staff":
        return actor.unit_id == consultation.unit_id
    return False


def image_for_reader(
    session: Session, *, key: str, actor: CurrentUser
) -> tuple[models.Attachment, models.Consultation | None, str, str]:
    """读取授权，返回 (附件, 咨询, 实际读取的对象键, MIME)。

    - 公开遮挡副本键：公开咨询对所有登录用户可读；非公开时按咨询归属授权；
    - 原图键：已有公开遮挡副本时只允许本人／目标单位经办人／管理员读取；未打码时
      已办结公开咨询对所有登录用户可读，否则按咨询归属授权。
    """

    from consultation_service import storage

    if not storage.is_valid_key(key):
        raise AppError(ErrorCode.NOT_FOUND, "图片不存在")
    attachment = session.scalars(
        select(models.Attachment).where(
            or_(
                models.Attachment.storage_key == key,
                models.Attachment.public_storage_key == key,
            )
        )
    ).one_or_none()
    if attachment is None:
        raise AppError(ErrorCode.NOT_FOUND, "图片不存在")
    if attachment.consultation_id is None:
        if attachment.uploader_id != actor.id and actor.role != "admin":
            raise AppError(ErrorCode.NOT_FOUND, "图片不存在")
        return attachment, None, attachment.storage_key, attachment.mime
    consultation = _consultation_or_404(session, attachment.consultation_id)
    if attachment.public_storage_key == key:
        if not _is_public(consultation):
            _load_for_actor(session, consultation.id, actor)
        return (
            attachment,
            consultation,
            attachment.public_storage_key,
            attachment.public_mime or attachment.mime,
        )
    # 原图键
    if attachment.public_storage_key is not None:
        if not _can_view_original(consultation, actor):
            raise AppError(ErrorCode.NOT_FOUND, "图片不存在")
        return attachment, consultation, attachment.storage_key, attachment.mime
    if _is_public(consultation):
        return attachment, consultation, attachment.storage_key, attachment.mime
    _load_for_actor(session, consultation.id, actor)
    return attachment, consultation, attachment.storage_key, attachment.mime


def list_admin_consultation_images(
    session: Session, *, actor: CurrentUser, params: PageParams
) -> dict[str, Any]:
    """管理员图片打码工作台：列出已办结公开且包含图片的咨询。"""

    if actor.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有学校管理员可以查看图片打码列表")
    with_images = select(models.Attachment.consultation_id).where(
        models.Attachment.consultation_id.is_not(None)
    )
    query = select(models.Consultation).where(
        models.Consultation.id.in_(with_images),
        models.Consultation.status == CLOSED,
        models.Consultation.visibility == "public",
    )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(models.Consultation.closed_at.desc(), models.Consultation.id.desc())
        .offset(params.offset)
        .limit(params.limit)
    )
    items = [
        {
            "consultation_id": row.id,
            "type": row.type,
            "topic_name": row.topic_name,
            "unit_name": row.unit_name,
            "closed_at": _iso(row.closed_at),
            "row_version": row.row_version,
            "images": _admin_image_view(_attachments(session, row.id)),
        }
        for row in rows
    ]
    return build_page(items, params, total)


def redact_image(
    session: Session,
    *,
    actor: CurrentUser,
    consultation_id: int,
    image_id: int,
    filename: str | None,
    content_type: str,
    content: bytes,
    reason: str,
) -> dict[str, Any]:
    """管理员人工确认图片打码：保存公开遮挡副本，原图保持不动。"""

    _require_admin(actor, "只有学校管理员可以对公开图片进行打码")
    reason = reason.strip()
    if len(reason) < 4:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "原因至少 4 个字",
            field_errors={"reason": "原因至少 4 个字"},
        )
    from consultation_service import storage

    if content_type not in storage.ALLOWED_MIME:
        raise AppError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, "遮挡副本只支持 jpg 与 png 图片")
    if not content:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "遮挡副本不能为空",
            field_errors={"file": "遮挡副本不能为空"},
        )
    settings = get_settings()
    if len(content) > settings.max_image_bytes:
        raise AppError(
            ErrorCode.PAYLOAD_TOO_LARGE,
            f"单张图片不能超过 {settings.max_image_bytes // 1024 // 1024} MB",
        )
    _verify_image_bytes(content, content_type)
    consultation = _consultation_or_404(session, consultation_id, for_update=True)
    if not _is_public(consultation):
        raise AppError(ErrorCode.CONFLICT, "只有已办结且公开的咨询可以处理公开图片")
    attachment = session.scalars(
        select(models.Attachment)
        .where(
            models.Attachment.id == image_id,
            models.Attachment.consultation_id == consultation_id,
        )
        .with_for_update()
    ).one_or_none()
    if attachment is None:
        raise AppError(ErrorCode.NOT_FOUND, "图片不存在")
    before_public_key = attachment.public_storage_key
    public_key = storage.new_key(content_type)
    storage.save_image(public_key, content)
    attachment.public_storage_key = public_key
    attachment.public_mime = content_type
    attachment.public_size_bytes = len(content)
    attachment.redacted_at = _now()
    attachment.redacted_by = actor.id
    attachment.redaction_reason = reason
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="image_redacted",
        actor=actor,
        reason=reason,
        public_body="管理员已对公开图片进行遮挡处理",
        visibility="public",
        payload={
            "image_id": attachment.id,
            "original_filename": (filename or "")[:255] or None,
            "before_value": {"public_storage_key": before_public_key},
            "after_value": {"public_storage_key": public_key},
        },
    )
    _publication_changed(
        session, consultation, payload={"action": "replaced", "image_id": attachment.id}
    )
    _privacy_notification(
        session,
        consultation,
        reason=reason,
        decision="redact_image",
        finding_id=attachment.id,
    )
    session.flush()
    return {
        "consultation_id": consultation.id,
        "image": _admin_image_view([attachment])[0],
        "publication_action": "replaced",
    }


# ---------------------------------------------------------------- 视图


def student_status(consultation: models.Consultation) -> str:
    """学生端把“督办中”显示为处理中（需求：学生只看到处理中）。"""

    return PROCESSING if consultation.status == SUPERVISING else consultation.status


def _summary(
    consultation: models.Consultation,
    *,
    include_claimed: bool,
    student_view: bool = False,
) -> dict[str, Any]:
    data = {
        "id": consultation.id,
        "type": consultation.type,
        "topic_id": consultation.topic_id,
        "topic_name": consultation.topic_name,
        "unit_id": consultation.unit_id,
        "unit_name": consultation.unit_name,
        "status": student_status(consultation) if student_view else consultation.status,
        "student_status": student_status(consultation),
        "visibility": consultation.visibility,
        "claimed": consultation.claimed_by is not None,
        "row_version": consultation.row_version,
        "created_at": _iso(consultation.created_at),
        "updated_at": _iso(consultation.updated_at),
        "closed_at": _iso(consultation.closed_at),
        "summary": consultation.content[:80],
    }
    if include_claimed:
        data["claimed_by"] = consultation.claimed_by
    return data


def _events(
    session: Session, consultation_id: int, *, include_internal: bool
) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(models.TimelineEvent)
        .where(models.TimelineEvent.consultation_id == consultation_id)
        .order_by(models.TimelineEvent.id)
    )
    items: list[dict[str, Any]] = []
    for row in rows:
        if include_internal:
            items.append(
                {
                    "id": row.id,
                    "event_type": row.event_type,
                    "actor_id": row.actor_id,
                    "actor_role": row.actor_role,
                    "actor_unit_id": row.actor_unit_id,
                    "body": row.body,
                    "public_body": row.public_body,
                    "reason": row.reason,
                    "visibility": row.visibility,
                    "payload": row.payload,
                    "created_at": _iso(row.created_at),
                }
            )
            continue
        if row.event_type == "contact_record":
            # 本人可见全部联系结果（含非公开）的方式与结果；事件载荷不含电话号码。
            items.append(
                {
                    "id": row.id,
                    "event_type": row.event_type,
                    "actor_role": row.actor_role,
                    "text": row.body,
                    "method": row.payload.get("method"),
                    "is_public": bool(row.payload.get("is_public", False)),
                    "created_at": _iso(row.created_at),
                }
            )
            continue
        if row.visibility == "internal" and row.event_type in ("message", "rectification"):
            # 内部事件的用户本人时间线始终显示原始自用文本，不受管理员公开版本打码影响。
            text = row.body or STUDENT_EVENT_TEXT.get(row.event_type)
        else:
            text = row.public_body or STUDENT_EVENT_TEXT.get(row.event_type)
        if not text:
            continue
        items.append(
            {
                "id": row.id,
                "event_type": row.event_type,
                "actor_role": row.actor_role,
                "text": text,
                "created_at": _iso(row.created_at),
            }
        )
    return items


def _evaluations(session: Session, consultation_id: int, *, public_only: bool) -> list[dict]:
    query = select(models.Evaluation).where(models.Evaluation.consultation_id == consultation_id)
    if public_only:
        query = query.where(models.Evaluation.is_public.is_(True))
    rows = session.scalars(query.order_by(models.Evaluation.id))
    return [
        {
            "id": row.id,
            "kind": row.kind,
            "rating": row.rating,
            "comment": (
                row.public_comment
                if public_only and row.public_comment is not None
                else row.comment
            ),
            "is_public": row.is_public,
            "created_at": _iso(row.created_at),
        }
        for row in rows
    ]


def _rectifications(session: Session, consultation_id: int) -> list[dict]:
    rows = session.scalars(
        select(models.Rectification)
        .where(models.Rectification.consultation_id == consultation_id)
        .order_by(models.Rectification.round)
    )
    return [
        {
            "id": row.id,
            "round": row.round,
            "initiator": row.initiator,
            "description": row.description,
            "resolution": row.resolution,
            "created_at": _iso(row.created_at),
            "resolved_at": _iso(row.resolved_at),
        }
        for row in rows
    ]


def _contacts(session: Session, consultation_id: int, *, public_only: bool) -> list[dict]:
    query = select(models.ContactRecord).where(
        models.ContactRecord.consultation_id == consultation_id
    )
    if public_only:
        query = query.where(models.ContactRecord.is_public.is_(True))
    rows = session.scalars(query.order_by(models.ContactRecord.id))
    return [
        {
            "id": row.id,
            "method": row.method,
            "result": (
                row.public_result
                if public_only and row.public_result is not None
                else row.result
            ),
            "is_public": row.is_public,
            "created_at": _iso(row.created_at),
        }
        for row in rows
    ]


def detail_view(
    session: Session,
    consultation: models.Consultation,
    *,
    viewer: str,
    actor: CurrentUser,
    identity: InternalClient,
) -> dict[str, Any]:
    """详情视图：viewer 为 owner／staff／admin，字段按角色白名单给出。"""

    include_internal = viewer in ("staff", "admin")
    data = _summary(consultation, include_claimed=include_internal)
    data.update(
        {
            "content": consultation.content,
            "public_content": consultation.public_content,
            "identity_visible_to_unit": consultation.identity_visible_to_unit,
            "identity_visible_to_students": consultation.identity_visible_to_students,
            "phone_included": consultation.phone_included,
            "final_reply": consultation.final_reply,
            "claimed_at": _iso(consultation.claimed_at),
            "stage_due_at": consultation.stage_due_at.isoformat()
            if consultation.stage_due_at
            else None,
            "cancelled_at": _iso(consultation.cancelled_at),
            "events": _events(session, consultation.id, include_internal=include_internal),
            "images": _image_view(
                _attachments(session, consultation.id), include_redaction=True
            ),
            # 参与者（本人／目标单位／管理员）能看到全部评价，公开厅只展示公开评价。
            "evaluations": _evaluations(session, consultation.id, public_only=False),
            "rectifications": _rectifications(session, consultation.id),
            "contact_records": _contacts(
                session, consultation.id, public_only=False
            ),
        }
    )
    if viewer == "owner":
        # 学生不得看到内部“督办中”和督办计时细节；列表与详情保持一致。
        data["status"] = student_status(consultation)
        data["stage_due_at"] = None
        data["phone"] = consultation.phone_snapshot
        data["student_id"] = consultation.student_id
        return data
    if viewer == "admin" or consultation.identity_visible_to_unit:
        # 对部门匿名时连内部数字用户 ID 也不向经办单位暴露。
        data["student_id"] = consultation.student_id
    data["phone"] = None
    if viewer == "admin":
        data["phone"] = consultation.phone_snapshot
    elif consultation.identity_visible_to_unit and consultation.claimed_by == actor.id:
        data["phone"] = consultation.phone_snapshot
    if consultation.identity_visible_to_unit:
        projection = _student_identity(identity, consultation.student_id) or {}
        data["student"] = {
            "display_name": projection.get("display_name"),
            "student_no": projection.get("student_no"),
            "identity_category": projection.get("identity_category"),
            "unit_name": projection.get("unit_name"),
        }
    else:
        data["student"] = None
    return data


def public_view(
    session: Session,
    consultation: models.Consultation,
    *,
    identity: InternalClient,
    faq: bool = False,
) -> dict[str, Any]:
    """公开厅视图：公开版本正文、最终答复、公开联系／评价记录及可选实名姓名。"""

    events = [
        {
            "id": row["id"],
            "event_type": row["event_type"],
            "text": row["public_body"],
            "created_at": row["created_at"],
        }
        for row in _events(session, consultation.id, include_internal=True)
        if row["public_body"]
        and (row["visibility"] == "public" or row["event_type"] == "rectification")
    ]
    attachments = _attachments(session, consultation.id)
    # 仅当学生在提交时主动选择实名显示姓名时，取身份投影的 display_name；
    # 绝不输出学号／工号、学院、电话或身份类别。
    author_name = None
    if consultation.identity_visible_to_students:
        projection = _student_identity(identity, consultation.student_id) or {}
        author_name = projection.get("display_name")
    return {
        "id": consultation.id,
        "type": consultation.type,
        "topic_id": consultation.topic_id,
        "topic_name": consultation.topic_name,
        "unit_id": consultation.unit_id,
        "unit_name": consultation.unit_name,
        "author_name": author_name,
        "question": consultation.public_content,
        "answer": consultation.final_reply,
        "rectifications": _public_rectification_texts(session, consultation.id),
        "closed_at": _iso(consultation.closed_at),
        "created_at": _iso(consultation.created_at),
        "redacted": consultation.redacted_at is not None
        or any(row.redacted_at is not None for row in attachments),
        "faq": faq,
        "events": events,
        "evaluations": _evaluations(session, consultation.id, public_only=True),
        "contact_records": _contacts(session, consultation.id, public_only=True),
        "images": _image_view(attachments, public=True),
    }


def public_projection(session: Session, consultation_id: int) -> dict[str, Any]:
    consultation = _consultation_or_404(session, consultation_id)
    if not _is_public(consultation):
        raise AppError(ErrorCode.NOT_FOUND, "公开内容不存在")
    return {
        "consultation_id": consultation.id,
        "type": consultation.type,
        "topic_id": consultation.topic_id,
        "topic_name": consultation.topic_name,
        "unit_id": consultation.unit_id,
        "unit_name": consultation.unit_name,
        "question": consultation.public_content,
        "answer": consultation.final_reply,
        "rectifications": _public_rectification_texts(session, consultation.id),
        "closed_at": _iso(consultation.closed_at),
        "row_version": consultation.row_version,
    }


def list_public_projections(session: Session, *, limit: int = 50) -> list[dict[str, Any]]:
    """供 AI 服务读取的已办结公开投影列表（只含公开版本，按办结时间倒序）。"""

    rows = list(
        session.scalars(
            _public_query()
            .order_by(models.Consultation.closed_at.desc(), models.Consultation.id.desc())
            .limit(limit)
        )
    )
    return [
        {
            "consultation_id": row.id,
            "type": row.type,
            "topic_id": row.topic_id,
            "topic_name": row.topic_name,
            "unit_id": row.unit_id,
            "unit_name": row.unit_name,
            "question": row.public_content,
            "answer": row.final_reply,
            "rectifications": _public_rectification_texts(session, row.id),
            "closed_at": _iso(row.closed_at),
            "row_version": row.row_version,
        }
        for row in rows
    ]


# ---------------------------------------------------------------- F05 超时、督办与 outbox


def due_consultations(
    session: Session,
    *,
    at: datetime | None = None,
    rule_version: int | None = None,
    limit: int = 100,
    after_id: int = 0,
) -> dict[str, Any]:
    """返回已超过当前阶段时限、仍可转督办中的咨询（最小投影）。"""

    at_utc = _normalize_at(at)
    at_date = _beijing_date(at_utc)
    query = select(models.Consultation).where(
        models.Consultation.status == PROCESSING,
        models.Consultation.claimed_by.is_not(None),
        models.Consultation.stage_due_at.is_not(None),
        models.Consultation.stage_due_at < at_date,
    )
    if rule_version is not None:
        query = query.where(models.Consultation.stage_rule_version == rule_version)
    if after_id:
        # 按咨询 ID 的游标分页，worker 可继续扫描全部超时项，不被已失败的任务阻塞。
        query = query.where(models.Consultation.id > after_id)
    rows = list(
        session.scalars(
            query.order_by(models.Consultation.id.asc()).limit(limit)
        )
    )
    return {
        "at": _iso(at_utc),
        "rule_version": rule_version,
        "items": [
            {
                "consultation_id": row.id,
                "unit_id": row.unit_id,
                "claimed_by": row.claimed_by,
                "status": row.status,
                "stage_no": row.stage_no,
                "stage_started_at": _iso(row.stage_started_at),
                "stage_due_at": row.stage_due_at.isoformat()
                if row.stage_due_at
                else None,
                "rule_version": row.stage_rule_version,
                "first_reply_at": _iso(row.first_reply_at),
            }
            for row in rows
        ],
        "count": len(rows),
    }


def _supervision_view(
    row: models.Supervision,
    *,
    consultation: models.Consultation,
    created: bool,
) -> dict[str, Any]:
    return {
        "supervision_id": row.id,
        "consultation_id": row.consultation_id,
        "trigger_type": row.trigger_type,
        "rule_version": row.rule_version,
        "stage_no": row.stage_no,
        "due_at": row.due_at.isoformat(),
        "status": row.status,
        "created": created,
        "consultation_status": consultation.status,
        "created_at": _iso(row.created_at),
    }


def auto_supervise(
    session: Session,
    *,
    consultation_id: int,
    stage_no: int,
    rule_version: int,
    at: datetime | None = None,
) -> dict[str, Any]:
    """超时受理：幂等创建自动督办，并把咨询主状态原子转为督办中。"""

    at_utc = _normalize_at(at)
    consultation = _consultation_or_404(session, consultation_id, for_update=True)
    dedup_key = f"{consultation_id}:{rule_version}:{stage_no}"
    existing = session.scalars(
        select(models.Supervision).where(models.Supervision.dedup_key == dedup_key)
    ).one_or_none()
    if existing is not None:
        # 重复扫描／重试直接返回原记录，不改状态、不再写事件。
        return _supervision_view(existing, consultation=consultation, created=False)

    if consultation.status != PROCESSING:
        raise AppError(ErrorCode.CONFLICT, "咨询当前状态不允许自动督办")
    if consultation.claimed_by is None:
        raise AppError(ErrorCode.CONFLICT, "咨询尚无当前经办人，不能自动督办")
    if (
        consultation.stage_no != stage_no
        or consultation.stage_rule_version != rule_version
    ):
        raise AppError(ErrorCode.CONFLICT, "阶段已前进或时限规则已变更，请重新扫描")
    if (
        consultation.stage_due_at is None
        or _beijing_date(at_utc) <= consultation.stage_due_at
    ):
        raise AppError(ErrorCode.CONFLICT, "当前阶段尚未超过时限")

    now = _now()
    supervision = models.Supervision(
        consultation_id=consultation.id,
        trigger_type="timeout",
        rule_version=rule_version,
        stage_no=stage_no,
        due_at=consultation.stage_due_at,
        status="open",
        dedup_key=dedup_key,
    )
    session.add(supervision)
    session.flush()
    consultation.status = SUPERVISING
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="supervision",
        actor=None,
        body=f"阶段超时，自动督办 #{supervision.id}",
        visibility="internal",
        payload={
            "supervision_id": supervision.id,
            "rule_version": rule_version,
            "stage_no": stage_no,
            "due_at": consultation.stage_due_at.isoformat(),
        },
    )
    _outbox(
        session,
        event_type="supervision.created.v1",
        consultation=consultation,
        payload={
            "supervision_id": supervision.id,
            "rule_version": rule_version,
            "stage_no": stage_no,
            "trigger_type": "timeout",
        },
    )
    session.flush()
    session.refresh(supervision)
    return _supervision_view(supervision, consultation=consultation, created=True)


def pending_outbox_events(session: Session, *, limit: int = 100) -> dict[str, Any]:
    """notification 消费者读取尚未确认的 outbox 事件。"""

    rows = list(
        session.scalars(
            select(models.OutboxEvent)
            .where(models.OutboxEvent.notification_consumed_at.is_(None))
            .order_by(models.OutboxEvent.id.asc())
            .limit(limit)
        )
    )
    return {
        "items": [
            {
                "id": row.id,
                "event_type": row.event_type,
                "aggregate_id": row.aggregate_id,
                "payload": row.payload,
                "occurred_at": _iso(row.occurred_at),
            }
            for row in rows
        ],
        "count": len(rows),
    }


def ack_outbox_event(session: Session, *, event_id: int) -> dict[str, Any]:
    row = session.scalars(
        select(models.OutboxEvent)
        .where(models.OutboxEvent.id == event_id)
        .with_for_update()
    ).one_or_none()
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, "outbox 事件不存在")
    if row.notification_consumed_at is None:
        row.notification_consumed_at = _now()
    session.flush()
    return {"event_id": row.id, "consumed": True}


# ---------------------------------------------------------------- 学生动作


def create_consultation(
    session: Session,
    *,
    actor: CurrentUser,
    payload,
    directory: InternalClient,
    identity: InternalClient,
) -> dict[str, Any]:
    topic = _topic_or_404(directory, payload.topic_id)
    unit = _unit_or_404(directory, payload.unit_id)
    _require_topic_unit(directory, topic["topic_id"], unit["unit_id"])
    phone = None
    if payload.phone_included:
        phone = _student_phone(identity, actor.id)
        if not phone:
            raise AppError(
                ErrorCode.VALIDATION_FAILED,
                "账号未预留电话，无法带入",
                field_errors={"phone_included": "账号未预留电话"},
            )
    consultation = models.Consultation(
        type=payload.type,
        topic_id=topic["topic_id"],
        topic_name=topic["name"],
        unit_id=unit["unit_id"],
        unit_name=unit["name"],
        student_id=actor.id,
        content=payload.content,
        public_content=payload.content,
        visibility=payload.visibility,
        identity_visible_to_unit=payload.identity_visible_to_unit,
        identity_visible_to_students=payload.identity_visible_to_students,
        phone_included=payload.phone_included,
        phone_snapshot=phone,
        status=PENDING,
        row_version=1,
    )
    session.add(consultation)
    session.flush()
    _attach_images(
        session,
        consultation=consultation,
        uploader_id=actor.id,
        image_ids=payload.image_ids,
    )
    _event(
        session,
        consultation=consultation,
        event_type="created",
        actor=actor,
        body=payload.content,
        public_body=payload.content,
        payload={
            "visibility": payload.visibility,
            "identity_visible_to_unit": payload.identity_visible_to_unit,
            "identity_visible_to_students": payload.identity_visible_to_students,
            "phone_included": payload.phone_included,
        },
    )
    _outbox(session, event_type="consultation.created.v1", consultation=consultation)
    _scan_public_text(
        session,
        consultation,
        source_type="public_content",
        source_id=None,
        text=consultation.public_content,
    )
    session.flush()
    return {"consultation_id": consultation.id, "status": consultation.status, "row_version": 1}


def update_consultation(
    session: Session,
    *,
    actor: CurrentUser,
    consultation_id: int,
    payload,
    identity: InternalClient,
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    if actor.role != "student":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有提问学生可以修改原文")
    if consultation.status != PENDING or consultation.claimed_by is not None:
        raise AppError(ErrorCode.CONFLICT, "已被受理或已结束的咨询不能修改原文")
    _check_expected(consultation, payload.expected_version)
    before_content = consultation.content
    before_public_content = consultation.public_content
    before_images = [row.id for row in _attachments(session, consultation.id)]
    if payload.phone_included is not None:
        if payload.phone_included and not consultation.phone_snapshot:
            phone = _student_phone(identity, actor.id)
            if not phone:
                raise AppError(
                    ErrorCode.VALIDATION_FAILED,
                    "账号未预留电话，无法带入",
                    field_errors={"phone_included": "账号未预留电话"},
                )
            consultation.phone_snapshot = phone
        elif not payload.phone_included:
            consultation.phone_snapshot = None
        consultation.phone_included = payload.phone_included
    if payload.content is not None:
        _set_public_content(consultation, payload.content)
    if payload.identity_visible_to_unit is not None:
        consultation.identity_visible_to_unit = payload.identity_visible_to_unit
    if (
        payload.identity_visible_to_students is not None
        and payload.identity_visible_to_students != consultation.identity_visible_to_students
    ):
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "提交后不能自行变更对其他学生实名显示姓名的选择",
            field_errors={
                "identity_visible_to_students": "提交后不能自行变更对其他学生实名显示姓名的选择"
            },
        )
    if payload.image_ids is not None:
        _replace_images(
            session,
            consultation=consultation,
            uploader_id=actor.id,
            image_ids=payload.image_ids,
        )
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="edited",
        actor=actor,
        body=payload.content,
        reason=payload.reason,
        payload={
            "before_value": {"content": before_content, "public_content": before_public_content, "image_ids": before_images},
            "after_value": {
                "content": consultation.content,
                "public_content": consultation.public_content,
                "image_ids": [row.id for row in _attachments(session, consultation.id)],
            },
        },
    )
    if payload.content is not None:
        _scan_public_text(
            session,
            consultation,
            source_type="public_content",
            source_id=None,
            text=consultation.public_content,
        )
    session.flush()
    return detail_view(session, consultation, viewer="owner", actor=actor, identity=identity)


def cancel_consultation(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    if actor.role != "student" or consultation.student_id != actor.id:
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有提问学生可以取消咨询")
    if consultation.status != PENDING or consultation.claimed_by is not None:
        raise AppError(ErrorCode.CONFLICT, "已被受理或已结束的咨询不能取消")
    _check_expected(consultation, payload.expected_version)
    consultation.status = CANCELLED
    consultation.cancelled_at = _now()
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="cancelled",
        actor=actor,
        reason=payload.reason,
        public_body="学生已取消该咨询",
    )
    _outbox(session, event_type="consultation.cancelled.v1", consultation=consultation)
    session.flush()
    return {"consultation_id": consultation.id, "status": consultation.status}


def add_message(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload, identity: InternalClient
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    if actor.role != "student" or consultation.student_id != actor.id:
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有提问学生可以追加内容")
    if consultation.status not in (PENDING, PROCESSING, SUPERVISING):
        raise AppError(ErrorCode.CONFLICT, "咨询已结束，不能追加内容")
    _check_expected(consultation, payload.expected_version)
    _attach_images(
        session,
        consultation=consultation,
        uploader_id=actor.id,
        image_ids=payload.image_ids,
    )
    _bump(consultation)
    event = _event(
        session,
        consultation=consultation,
        event_type="message",
        actor=actor,
        body=payload.content,
        public_body=None,
    )
    session.flush()
    return detail_view(session, consultation, viewer="owner", actor=actor, identity=identity)


def list_my_consultations(
    session: Session,
    *,
    actor: CurrentUser,
    params: PageParams,
    status: str | None = None,
) -> dict[str, Any]:
    query = select(models.Consultation).where(models.Consultation.student_id == actor.id)
    if status:
        _validate_status(status)
        if status == SUPERVISING:
            # 学生端不存在“督办中”状态，也不允许通过筛选枚举内部督办中的咨询。
            raise AppError(
                ErrorCode.VALIDATION_FAILED,
                "状态取值不合法",
                field_errors={"status": "取值不合法"},
            )
        if status == PROCESSING:
            # 学生看到“处理中”包含内部的处理中与督办中。
            query = query.where(
                models.Consultation.status.in_((PROCESSING, SUPERVISING))
            )
        else:
            query = query.where(models.Consultation.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(models.Consultation.updated_at.desc(), models.Consultation.id.desc())
        .offset(params.offset)
        .limit(params.limit)
    )
    return build_page(
        [_summary(row, include_claimed=False, student_view=True) for row in rows],
        params,
        total,
    )


def my_detail(
    session: Session, *, actor: CurrentUser, consultation_id: int, identity: InternalClient
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor)
    if actor.role != "student" or consultation.student_id != actor.id:
        raise AppError(ErrorCode.NOT_FOUND, "咨询不存在")
    return detail_view(session, consultation, viewer="owner", actor=actor, identity=identity)


# ---------------------------------------------------------------- 公开大厅


def _validate_status(status: str) -> None:
    if status not in models.STATUSES:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "状态取值不合法",
            field_errors={"status": "取值不合法"},
        )


def _escape_like(keyword: str) -> str:
    return keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _public_query():
    return select(models.Consultation).where(
        models.Consultation.status == CLOSED,
        models.Consultation.visibility == "public",
    )


def list_public(
    session: Session,
    *,
    identity: InternalClient,
    params: PageParams,
    keyword: str | None = None,
    type: str | None = None,
    topic_id: int | None = None,
    unit_id: int | None = None,
    tab: str = "all",
) -> dict[str, Any]:
    if tab not in ("all", "faq"):
        raise AppError(
            ErrorCode.VALIDATION_FAILED, "tab 取值不合法", field_errors={"tab": "取值不合法"}
        )
    if type is not None and type not in models.CONSULTATION_TYPES:
        raise AppError(
            ErrorCode.VALIDATION_FAILED, "类型取值不合法", field_errors={"type": "取值不合法"}
        )
    query = _public_query()
    if keyword:
        pattern = f"%{_escape_like(keyword)}%"
        query = query.where(
            or_(
                models.Consultation.public_content.ilike(pattern, escape="\\"),
                models.Consultation.final_reply.ilike(pattern, escape="\\"),
            )
        )
    if type:
        query = query.where(models.Consultation.type == type)
    if topic_id:
        query = query.where(models.Consultation.topic_id == topic_id)
    if unit_id:
        query = query.where(models.Consultation.unit_id == unit_id)
    if tab == "faq":
        query = query.where(
            models.Consultation.id.in_(
                select(models.FaqNomination.consultation_id).where(
                    models.FaqNomination.status == "approved"
                )
            )
        )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(
        session.scalars(
            query.order_by(models.Consultation.closed_at.desc(), models.Consultation.id.desc())
            .offset(params.offset)
            .limit(params.limit)
        )
    )
    faq_ids: set[int] = set()
    if rows:
        faq_ids = set(
            session.scalars(
                select(models.FaqNomination.consultation_id).where(
                    models.FaqNomination.status == "approved",
                    models.FaqNomination.consultation_id.in_([row.id for row in rows]),
                )
            )
        )
    return build_page(
        [
            public_view(session, row, identity=identity, faq=row.id in faq_ids)
            for row in rows
        ],
        params,
        total,
    )


def public_detail(
    session: Session, *, identity: InternalClient, consultation_id: int
) -> dict[str, Any]:
    consultation = _consultation_or_404(session, consultation_id)
    if not _is_public(consultation):
        raise AppError(ErrorCode.NOT_FOUND, "公开内容不存在")
    faq = (
        session.scalar(
            select(func.count())
            .select_from(models.FaqNomination)
            .where(
                models.FaqNomination.consultation_id == consultation.id,
                models.FaqNomination.status == "approved",
            )
        )
        or 0
    ) > 0
    return public_view(session, consultation, identity=identity, faq=faq)


def list_faq(
    session: Session, *, identity: InternalClient, params: PageParams
) -> dict[str, Any]:
    query = _public_query().where(
        models.Consultation.id.in_(
            select(models.FaqNomination.consultation_id).where(
                models.FaqNomination.status == "approved"
            )
        )
    )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(models.Consultation.closed_at.desc(), models.Consultation.id.desc())
        .offset(params.offset)
        .limit(params.limit)
    )
    return build_page(
        [public_view(session, row, identity=identity, faq=True) for row in rows],
        params,
        total,
    )


# ---------------------------------------------------------------- 单位办理


def list_unit_consultations(
    session: Session,
    *,
    actor: CurrentUser,
    params: PageParams,
    status: str | None = None,
    keyword: str | None = None,
    mine: bool = False,
) -> dict[str, Any]:
    if actor.role != "staff":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有单位经办人员可以查看本单位工作台")
    # 角色是经办人员但未归属单位时，不能把原因说成“不是经办人员”。
    if actor.unit_id is None:
        raise AppError(
            ErrorCode.FORBIDDEN, "账号尚未分配单位，请联系学校管理员在账号管理中设置所属单位"
        )
    query = select(models.Consultation).where(
        models.Consultation.unit_id == actor.unit_id,
        models.Consultation.status != CANCELLED,
    )
    if status:
        _validate_status(status)
        query = query.where(models.Consultation.status == status)
    if mine:
        query = query.where(models.Consultation.claimed_by == actor.id)
    if keyword:
        pattern = f"%{_escape_like(keyword)}%"
        query = query.where(
            or_(
                models.Consultation.content.ilike(pattern, escape="\\"),
                models.Consultation.topic_name.ilike(pattern, escape="\\"),
            )
        )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(models.Consultation.created_at.desc(), models.Consultation.id.desc())
        .offset(params.offset)
        .limit(params.limit)
    )
    return build_page([_summary(row, include_claimed=True) for row in rows], params, total)


def unit_detail(
    session: Session, *, actor: CurrentUser, consultation_id: int, identity: InternalClient
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor)
    if actor.role not in ("staff", "admin"):
        raise AppError(ErrorCode.NOT_FOUND, "咨询不存在")
    return detail_view(
        session,
        consultation,
        viewer="admin" if actor.role == "admin" else "staff",
        actor=actor,
        identity=identity,
    )


def admin_detail(
    session: Session, *, actor: CurrentUser, consultation_id: int, identity: InternalClient
) -> dict[str, Any]:
    """学校管理员查看单条咨询完整原文与办理记录（包含受限电话与内部时间线）。"""

    if actor.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有学校管理员可以查看咨询完整详情")
    consultation = _consultation_or_404(session, consultation_id)
    return detail_view(
        session, consultation, viewer="admin", actor=actor, identity=identity
    )


def claim(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload, directory: InternalClient
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    if actor.role != "staff":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有目标单位的经办人员可以认领")
    if consultation.status != PENDING:
        raise AppError(ErrorCode.CONFLICT, "该咨询已被认领或已结束")
    if consultation.claimed_by is not None:
        raise AppError(ErrorCode.CONFLICT, "该咨询已有经办人")
    _check_expected(consultation, payload.expected_version)
    consultation.status = PROCESSING
    consultation.claimed_by = actor.id
    consultation.claimed_at = _now()
    _start_stage(consultation, directory, at=consultation.claimed_at)
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="claimed",
        actor=actor,
        public_body="咨询已被受理，进入办理中",
        payload={
            "claimed_by": actor.id,
            "before_value": {"status": PENDING, "claimed_by": None},
            "after_value": {"status": consultation.status, "claimed_by": actor.id},
        },
    )
    _outbox(session, event_type="consultation.assigned_or_claimed.v1", consultation=consultation)
    session.flush()
    return {"consultation_id": consultation.id, "status": consultation.status, "row_version": consultation.row_version}


def _target_staff(identity: InternalClient, target_user_id: int) -> dict:
    projection = _student_identity(identity, target_user_id)
    if not projection or projection.get("role") != "staff" or not projection.get("is_active"):
        raise AppError(ErrorCode.NOT_FOUND, "目标经办人员不存在或已停用")
    if projection.get("unit_id") is None:
        raise AppError(ErrorCode.VALIDATION_FAILED, "目标经办人员未归属单位")
    return projection


def transfer(
    session: Session,
    *,
    actor: CurrentUser,
    consultation_id: int,
    payload,
    identity: InternalClient,
    directory: InternalClient,
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    _require_handler(consultation, actor)
    if consultation.status in (CLOSED, CANCELLED):
        raise AppError(ErrorCode.CONFLICT, "已结束的咨询不能转办")
    _check_expected(consultation, payload.expected_version)
    target = _target_staff(identity, payload.target_user_id)
    if actor.role == "staff" and target.get("unit_id") != consultation.unit_id:
        raise AppError(ErrorCode.VALIDATION_FAILED, "只能转给本单位其他经办人")
    previous = consultation.claimed_by
    previous_unit_id = consultation.unit_id
    if target.get("unit_id") != consultation.unit_id:
        consultation.unit_id = int(target["unit_id"])
        consultation.unit_name = target.get("unit_name") or consultation.unit_name
    consultation.claimed_by = payload.target_user_id
    consultation.claimed_at = _now()
    # 转办换了当前经办人，阶段时限从新经办人接手时重新起算。
    _start_stage(consultation, directory, at=consultation.claimed_at)
    if consultation.status in (PENDING, SUPERVISING):
        # 新阶段重新开始办理，不再停留在上一阶段的督办中。
        consultation.status = PROCESSING
        _resolve_supervisions(session, consultation.id, at=consultation.claimed_at)
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="transferred",
        actor=actor,
        reason=payload.reason,
        public_body="经办人已变更",
        payload={
            "from": previous,
            "to": payload.target_user_id,
            "before_value": {"claimed_by": previous, "unit_id": previous_unit_id},
            "after_value": {"claimed_by": payload.target_user_id, "unit_id": consultation.unit_id},
        },
    )
    _outbox(session, event_type="consultation.assigned_or_claimed.v1", consultation=consultation)
    session.flush()
    return {"consultation_id": consultation.id, "claimed_by": consultation.claimed_by}


def supplement_request(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    _require_handler(consultation, actor)
    _require_open_for_handling(consultation)
    _check_expected(consultation, payload.expected_version)
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="supplement_request",
        actor=actor,
        body=payload.content,
        public_body=payload.content,
        payload={"before_value": {"status": consultation.status}, "after_value": {"status": consultation.status}},
    )
    session.flush()
    return {"consultation_id": consultation.id, "row_version": consultation.row_version}


def publish_progress(
    session: Session,
    *,
    actor: CurrentUser,
    consultation_id: int,
    payload,
    directory: InternalClient,
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    _require_handler(consultation, actor)
    _require_open_for_handling(consultation)
    _check_expected(consultation, payload.expected_version)
    now = _now()
    if consultation.status == SUPERVISING:
        # 有效进展后按规则回到处理中。
        consultation.status = PROCESSING
    if consultation.first_reply_at is None:
        # 阶段进展计入首次回复。
        consultation.first_reply_at = now
    _resolve_supervisions(session, consultation.id, at=now)
    # 阶段完成，下一阶段从本次进展开始重新计时（同一咨询后续仍可再次超时）。
    _start_stage(consultation, directory, at=now)
    _bump(consultation)
    public_text = payload.public_body or payload.content
    event = _event(
        session,
        consultation=consultation,
        event_type="progress",
        actor=actor,
        body=payload.content,
        public_body=public_text,
        visibility="public",
    )
    _outbox(session, event_type="consultation.progress_changed.v1", consultation=consultation)
    session.flush()
    _scan_public_text(
        session,
        consultation,
        source_type="timeline_event",
        source_id=event.id,
        text=public_text,
    )
    session.flush()
    return {"consultation_id": consultation.id, "status": consultation.status}


def final_reply(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    _require_handler(consultation, actor)
    _require_open_for_handling(consultation)
    _check_expected(consultation, payload.expected_version)
    public_text = payload.public_body or payload.content
    consultation.final_reply = public_text
    if consultation.first_reply_at is None:
        consultation.first_reply_at = _now()
    consultation.status = CLOSED
    consultation.closed_at = _now()
    _resolve_supervisions(session, consultation.id, at=consultation.closed_at)
    unresolved = session.scalars(
        select(models.Rectification)
        .where(
            models.Rectification.consultation_id == consultation.id,
            models.Rectification.resolution.is_(None),
        )
        .order_by(models.Rectification.round.desc())
    ).first()
    if unresolved is not None:
        unresolved.resolution = payload.content
        unresolved.resolved_at = _now()
    _bump(consultation)
    event = _event(
        session,
        consultation=consultation,
        event_type="final_reply",
        actor=actor,
        body=payload.content,
        public_body=public_text,
        visibility="public",
    )
    _outbox(session, event_type="consultation.replied.v1", consultation=consultation)
    if consultation.visibility == "public":
        _publication_changed(session, consultation, payload={"action": "published"})
    session.flush()
    _scan_public_text(
        session,
        consultation,
        source_type="final_reply",
        source_id=event.id,
        text=public_text,
    )
    session.flush()
    return {"consultation_id": consultation.id, "status": consultation.status}


def withdraw_reply(
    session: Session,
    *,
    actor: CurrentUser,
    consultation_id: int,
    payload,
    directory: InternalClient,
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    _require_handler(consultation, actor)
    if consultation.status != CLOSED or not consultation.final_reply:
        raise AppError(ErrorCode.CONFLICT, "只有已办结且有最终答复的咨询可以撤销答复")
    _check_expected(consultation, payload.expected_version)
    previous = consultation.final_reply
    consultation.final_reply = None
    consultation.status = PROCESSING
    consultation.closed_at = None
    # 重新进入办理，按新阶段重新计时。
    _start_stage(consultation, directory)
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="reply_withdrawn",
        actor=actor,
        reason=payload.reason,
        public_body="最终答复已撤回，重新办理中",
        payload={"withdrawn_reply": previous},
    )
    _publication_changed(session, consultation, payload={"action": "retracted"})
    _supersede_consultation_findings(
        session,
        consultation.id,
        reason="最终答复已撤回，提示自动失效",
        source_type="final_reply",
    )
    session.flush()
    return {"consultation_id": consultation.id, "status": consultation.status}


def add_contact_record(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    _require_handler(consultation, actor)
    if consultation.status == CANCELLED:
        raise AppError(ErrorCode.CONFLICT, "已取消的咨询不能登记联系记录")
    _check_expected(consultation, payload.expected_version)
    if payload.method == "phone":
        if not consultation.phone_included or not consultation.phone_snapshot:
            raise AppError(ErrorCode.CONFLICT, "该咨询未带入电话，不能登记电话联系")
        if not consultation.identity_visible_to_unit and actor.role != "admin":
            raise AppError(ErrorCode.FORBIDDEN, "该咨询对部门匿名，不能登记电话联系")
    record = models.ContactRecord(
        consultation_id=consultation.id,
        recorder_id=actor.id,
        method=payload.method,
        result=payload.result,
        public_result=payload.result if payload.is_public else None,
        is_public=payload.is_public,
    )
    session.add(record)
    session.flush()
    _bump(consultation)
    event = _event(
        session,
        consultation=consultation,
        event_type="contact_record",
        actor=actor,
        body=payload.result,
        public_body=payload.result if payload.is_public else None,
        visibility="public" if payload.is_public else "internal",
        payload={
            "contact_record_id": record.id,
            "method": payload.method,
            "is_public": payload.is_public,
        },
    )
    _outbox(session, event_type="consultation.contact_recorded.v1", consultation=consultation)
    session.flush()
    if payload.is_public:
        _scan_public_text(
            session,
            consultation,
            source_type="timeline_event",
            source_id=event.id,
            text=payload.result,
        )
        session.flush()
    return {"consultation_id": consultation.id, "contact_record_id": record.id}


def handler_phone(
    session: Session, *, actor: CurrentUser, consultation_id: int
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor)
    _require_handler(consultation, actor)
    if not consultation.phone_included or not consultation.phone_snapshot:
        raise AppError(ErrorCode.CONFLICT, "该咨询未带入电话")
    if not consultation.identity_visible_to_unit and actor.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN, "该咨询对部门匿名，不提供电话")
    return {"consultation_id": consultation.id, "phone": consultation.phone_snapshot}


def add_evaluation(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload, follow_up: bool
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    if actor.role != "student" or consultation.student_id != actor.id:
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有提问学生可以评价")
    if consultation.status != CLOSED:
        raise AppError(ErrorCode.CONFLICT, "只有已办结的咨询可以评价")
    _check_expected(consultation, payload.expected_version)
    kind = EVALUATION_KIND_FOLLOW_UP if follow_up else EVALUATION_KIND_INITIAL
    exists = session.scalar(
        select(func.count())
        .select_from(models.Evaluation)
        .where(
            models.Evaluation.consultation_id == consultation.id,
            models.Evaluation.kind == kind,
        )
    )
    if exists:
        raise AppError(
            ErrorCode.CONFLICT, "已提交过追评" if follow_up else "已提交过评价，不能修改"
        )
    if follow_up:
        initial = session.scalar(
            select(func.count())
            .select_from(models.Evaluation)
            .where(
                models.Evaluation.consultation_id == consultation.id,
                models.Evaluation.kind == EVALUATION_KIND_INITIAL,
            )
        )
        if not initial:
            raise AppError(ErrorCode.CONFLICT, "请先提交首次评价")
    evaluation = models.Evaluation(
        consultation_id=consultation.id,
        kind=kind,
        student_id=actor.id,
        rating=payload.rating,
        comment=payload.comment,
        public_comment=payload.comment if payload.is_public else None,
        is_public=payload.is_public,
    )
    session.add(evaluation)
    session.flush()
    _bump(consultation)
    event = _event(
        session,
        consultation=consultation,
        event_type="evaluation_follow_up" if follow_up else "evaluation",
        actor=actor,
        body=payload.comment,
        public_body=payload.comment if payload.is_public else None,
        visibility="public" if payload.is_public else "internal",
        payload={
            "evaluation_id": evaluation.id,
            "rating": payload.rating,
            "is_public": payload.is_public,
        },
    )
    _outbox(session, event_type="consultation.evaluation_added.v1", consultation=consultation)
    session.flush()
    if payload.is_public and payload.comment:
        _scan_public_text(
            session,
            consultation,
            source_type="timeline_event",
            source_id=event.id,
            text=payload.comment,
        )
        session.flush()
    return {"consultation_id": consultation.id, "evaluation_id": evaluation.id, "kind": kind}


def add_rectification(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload, directory: InternalClient
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    _check_expected(consultation, payload.expected_version)
    if consultation.status != CLOSED:
        raise AppError(ErrorCode.CONFLICT, "只有已办结的咨询可以反馈未解决或主动追加整改")
    if actor.role == "student":
        if consultation.student_id != actor.id:
            raise AppError(ErrorCode.NOT_FOUND, "咨询不存在")
        initiator = "student"
    else:
        _require_handler(consultation, actor)
        initiator = "unit"
    rounds = (
        session.scalar(
            select(func.max(models.Rectification.round)).where(
                models.Rectification.consultation_id == consultation.id
            )
        )
        or 0
    )
    rectification = models.Rectification(
        consultation_id=consultation.id,
        round=rounds + 1,
        initiator=initiator,
        initiator_id=actor.id,
        description=payload.description,
    )
    session.add(rectification)
    # ST-10：学生反馈未解决→回到处理中；部门主动追加整改保持已办结并保留办结计时。
    if initiator == "student":
        now = _now()
        consultation.status = PROCESSING
        consultation.closed_at = None
        _start_stage(consultation, directory, at=now)
    _bump(consultation)
    # 整改说明属于公开咨询的公开内容：公开范围（visibility）为 public 时进入公开版本，
    # 即使学生反馈未解决会暂时回到处理中，再次办结后仍应出现在公开详情与 AI 语料。
    rectification_public = consultation.visibility == "public"
    event = _event(
        session,
        consultation=consultation,
        event_type="rectification",
        actor=actor,
        body=payload.description,
        public_body=payload.description if rectification_public else None,
        visibility="public" if rectification_public else "internal",
        payload={"round": rectification.round, "initiator": initiator},
    )
    _outbox(session, event_type="consultation.progress_changed.v1", consultation=consultation)
    if _is_public(consultation):
        _publication_changed(session, consultation, payload={"action": "rectification"})
    session.flush()
    if rectification_public:
        _scan_public_text(
            session,
            consultation,
            source_type="timeline_event",
            source_id=event.id,
            text=payload.description,
        )
        session.flush()
    return {
        "consultation_id": consultation.id,
        "rectification_id": rectification.id,
        "round": rectification.round,
        "status": consultation.status,
    }


def confirm_resolved(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    if actor.role != "student" or consultation.student_id != actor.id:
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有提问学生可以确认已解决")
    if consultation.status != CLOSED or not consultation.final_reply:
        raise AppError(ErrorCode.CONFLICT, "只有已办结且有最终答复的咨询可以确认解决")
    _check_expected(consultation, payload.expected_version)
    latest = session.scalars(
        select(models.Rectification)
        .where(models.Rectification.consultation_id == consultation.id)
        .order_by(models.Rectification.round.desc())
    ).first()
    if latest is not None and latest.initiator == "student" and latest.resolution is None:
        raise AppError(ErrorCode.CONFLICT, "办理单位尚未答复整改，不能确认已解决")
    if latest is not None and latest.resolution is None:
        latest.resolution = "学生确认已解决"
        latest.resolved_at = _now()
    consultation.status = CLOSED
    consultation.closed_at = _now()
    _resolve_supervisions(session, consultation.id, at=consultation.closed_at)
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="resolved_confirmed",
        actor=actor,
        public_body="学生已确认问题解决",
    )
    _outbox(session, event_type="consultation.closed.v1", consultation=consultation)
    session.flush()
    return {"consultation_id": consultation.id, "status": consultation.status}


def close_consultation(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload
) -> dict[str, Any]:
    consultation = _load_for_actor(session, consultation_id, actor, for_update=True)
    _require_handler(consultation, actor)
    if consultation.status not in (PROCESSING, SUPERVISING, CLOSED):
        raise AppError(ErrorCode.CONFLICT, "当前状态不能关闭")
    _check_expected(consultation, payload.expected_version)
    if not consultation.final_reply:
        raise AppError(ErrorCode.CONFLICT, "办结前需要先给出最终答复")
    latest = session.scalars(
        select(models.Rectification)
        .where(models.Rectification.consultation_id == consultation.id)
        .order_by(models.Rectification.round.desc())
    ).first()
    if latest is not None and latest.initiator == "student" and latest.resolution is None:
        raise AppError(ErrorCode.CONFLICT, "学生反馈未解决，暂不能关闭")
    previous_status = consultation.status
    consultation.status = CLOSED
    consultation.closed_at = consultation.closed_at or _now()
    _resolve_supervisions(session, consultation.id, at=_now())
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="closed",
        actor=actor,
        body=payload.note,
        public_body=payload.note or "部门已关闭该咨询",
        payload={
            "before_value": {"status": previous_status},
            "after_value": {"status": consultation.status},
        },
    )
    _outbox(session, event_type="consultation.closed.v1", consultation=consultation)
    session.flush()
    return {"consultation_id": consultation.id, "status": consultation.status}


# ---------------------------------------------------------------- 管理员动作


def list_admin_consultations(
    session: Session,
    *,
    actor: CurrentUser,
    params: PageParams,
    status: str | None = None,
    unit_id: int | None = None,
    unclaimed: bool = False,
) -> dict[str, Any]:
    if actor.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有学校管理员可以查看全部咨询")
    query = select(models.Consultation)
    if status:
        _validate_status(status)
        query = query.where(models.Consultation.status == status)
    if unit_id:
        query = query.where(models.Consultation.unit_id == unit_id)
    if unclaimed:
        query = query.where(models.Consultation.claimed_by.is_(None))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(models.Consultation.created_at.desc(), models.Consultation.id.desc())
        .offset(params.offset)
        .limit(params.limit)
    )
    return build_page([_summary(row, include_claimed=True) for row in rows], params, total)


def assign(
    session: Session,
    *,
    actor: CurrentUser,
    consultation_id: int,
    payload,
    identity: InternalClient,
    directory: InternalClient,
    reassign: bool,
) -> dict[str, Any]:
    consultation = _consultation_or_404(session, consultation_id, for_update=True)
    if actor.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有学校管理员可以分派或改派")
    if consultation.status in (CLOSED, CANCELLED):
        raise AppError(ErrorCode.CONFLICT, "已结束的咨询不能分派")
    if reassign and consultation.claimed_by is None:
        raise AppError(ErrorCode.CONFLICT, "该咨询尚未认领，不能改派")
    if not reassign and consultation.claimed_by is not None:
        raise AppError(ErrorCode.CONFLICT, "该咨询已有经办人，请使用改派")
    _check_expected(consultation, payload.expected_version)
    target = _target_staff(identity, payload.target_user_id)
    previous = consultation.claimed_by
    previous_status = consultation.status
    consultation.unit_id = int(target["unit_id"])
    consultation.unit_name = target.get("unit_name") or consultation.unit_name
    consultation.claimed_by = payload.target_user_id
    consultation.claimed_at = _now()
    consultation.status = PROCESSING
    _start_stage(consultation, directory, at=consultation.claimed_at)
    _resolve_supervisions(session, consultation.id, at=consultation.claimed_at)
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="reassigned" if reassign else "assigned",
        actor=actor,
        reason=payload.reason,
        public_body="咨询已分派给办理单位" if not reassign else "咨询已改派",
        payload={
            "from": previous,
            "to": payload.target_user_id,
            "unit_id": consultation.unit_id,
            "before_value": {"claimed_by": previous, "status": previous_status},
            "after_value": {"claimed_by": payload.target_user_id, "status": consultation.status},
        },
    )
    _outbox(session, event_type="consultation.assigned_or_claimed.v1", consultation=consultation)
    session.flush()
    return {
        "consultation_id": consultation.id,
        "claimed_by": consultation.claimed_by,
        "unit_id": consultation.unit_id,
    }


def direct_update(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload
) -> dict[str, Any]:
    consultation = _consultation_or_404(session, consultation_id, for_update=True)
    if actor.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有学校管理员可以直接更新咨询")
    if consultation.status != PENDING or consultation.claimed_by is not None:
        raise AppError(ErrorCode.CONFLICT, "仅未被认领的待受理咨询可由管理员直接更新")
    _check_expected(consultation, payload.expected_version)
    before_content = consultation.content
    before_public_content = consultation.public_content
    before_visibility = consultation.visibility
    if payload.content is not None:
        _set_public_content(consultation, payload.content)
    if payload.visibility is not None:
        consultation.visibility = payload.visibility
    if payload.identity_visible_to_unit is not None:
        consultation.identity_visible_to_unit = payload.identity_visible_to_unit
    if payload.identity_visible_to_students is not None:
        consultation.identity_visible_to_students = payload.identity_visible_to_students
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="edited",
        actor=actor,
        body=payload.content,
        reason=payload.reason,
        payload={
            "by": "admin",
            "before_value": {"content": before_content, "public_content": before_public_content, "visibility": before_visibility},
            "after_value": {
                "content": consultation.content,
                "public_content": consultation.public_content,
                "visibility": consultation.visibility,
            },
        },
    )
    if payload.content is not None:
        _scan_public_text(
            session,
            consultation,
            source_type="public_content",
            source_id=None,
            text=consultation.public_content,
        )
    session.flush()
    return {"consultation_id": consultation.id, "row_version": consultation.row_version}


def direct_close(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload
) -> dict[str, Any]:
    consultation = _consultation_or_404(session, consultation_id, for_update=True)
    if actor.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有学校管理员可以直接关闭咨询")
    if consultation.status != PENDING or consultation.claimed_by is not None:
        raise AppError(ErrorCode.CONFLICT, "管理员只能直接关闭未认领的待受理咨询")
    _check_expected(consultation, payload.expected_version)
    before_status = consultation.status
    consultation.status = CLOSED
    consultation.closed_at = _now()
    _resolve_supervisions(session, consultation.id, at=consultation.closed_at)
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="closed",
        actor=actor,
        body=payload.note,
        reason=payload.reason,
        public_body=payload.note or "咨询已由学校管理员关闭",
        payload={
            "before_value": {"status": before_status, "claimed_by": None},
            "after_value": {"status": consultation.status, "claimed_by": None},
        },
    )
    _outbox(session, event_type="consultation.closed.v1", consultation=consultation)
    _publication_changed(session, consultation, payload={"action": "published"})
    session.flush()
    return {"consultation_id": consultation.id, "status": consultation.status}


def void_consultation(
    session: Session, *, actor: CurrentUser, consultation_id: int, payload
) -> dict[str, Any]:
    consultation = _consultation_or_404(session, consultation_id, for_update=True)
    if actor.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有学校管理员可以作废咨询")
    if consultation.status not in (PENDING, PROCESSING, SUPERVISING):
        raise AppError(ErrorCode.CONFLICT, "只有待受理或办理中的咨询可以作废")
    _check_expected(consultation, payload.expected_version)
    before_status = consultation.status
    consultation.status = CANCELLED
    consultation.cancelled_at = _now()
    _resolve_supervisions(session, consultation.id, at=consultation.cancelled_at)
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="voided",
        actor=actor,
        reason=payload.reason,
        public_body="该咨询已作废",
        payload={
            "before_value": {"status": before_status},
            "after_value": {"status": consultation.status},
        },
    )
    _publication_changed(session, consultation, payload={"action": "retracted"})
    session.flush()
    return {"consultation_id": consultation.id, "status": consultation.status}


# ---------------------------------------------------------------- 常见问题与隐私申请


def nominate_faq(
    session: Session, *, actor: CurrentUser, payload
) -> dict[str, Any]:
    consultation = _consultation_or_404(session, payload.consultation_id)
    if actor.role not in ("staff", "admin"):
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有办理单位或学校管理员可以提出常见问题标记")
    if actor.role == "staff" and actor.unit_id != consultation.unit_id:
        raise AppError(ErrorCode.NOT_FOUND, "咨询不存在")
    if not _is_public(consultation):
        raise AppError(ErrorCode.CONFLICT, "只有已办结且公开的咨询可以标记为常见问题")
    pending = session.scalar(
        select(func.count())
        .select_from(models.FaqNomination)
        .where(
            models.FaqNomination.consultation_id == consultation.id,
            models.FaqNomination.status == "pending",
        )
    )
    if pending:
        raise AppError(ErrorCode.CONFLICT, "该咨询已有待审批的常见问题申请")
    nomination = models.FaqNomination(
        consultation_id=consultation.id,
        unit_id=consultation.unit_id,
        proposer_id=actor.id,
        reason=payload.reason,
    )
    session.add(nomination)
    session.flush()
    return _nomination_view(nomination)


def _nomination_view(row: models.FaqNomination) -> dict[str, Any]:
    return {
        "id": row.id,
        "consultation_id": row.consultation_id,
        "unit_id": row.unit_id,
        "proposer_id": row.proposer_id,
        "reason": row.reason,
        "status": row.status,
        "decided_by": row.decided_by,
        "decided_at": _iso(row.decided_at),
        "decision_reason": row.decision_reason,
        "created_at": _iso(row.created_at),
    }


def list_nominations(
    session: Session,
    *,
    actor: CurrentUser,
    params: PageParams,
    status: str | None = None,
) -> dict[str, Any]:
    query = select(models.FaqNomination)
    if actor.role == "admin":
        pass
    elif actor.role == "staff" and actor.unit_id is not None:
        query = query.where(models.FaqNomination.unit_id == actor.unit_id)
    else:
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "无权查看常见问题申请")
    if status:
        query = query.where(models.FaqNomination.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(models.FaqNomination.id.desc()).offset(params.offset).limit(params.limit)
    )
    return build_page([_nomination_view(row) for row in rows], params, total)


def decide_nomination(
    session: Session, *, actor: CurrentUser, nomination_id: int, payload
) -> dict[str, Any]:
    if actor.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有学校管理员可以审批常见问题标记")
    nomination = session.scalars(
        select(models.FaqNomination).where(models.FaqNomination.id == nomination_id).with_for_update()
    ).one_or_none()
    if nomination is None:
        raise AppError(ErrorCode.NOT_FOUND, "申请不存在")
    if nomination.status != "pending":
        raise AppError(ErrorCode.CONFLICT, "该申请已处理")
    nomination.status = payload.status
    nomination.decided_by = actor.id
    nomination.decided_at = _now()
    nomination.decision_reason = payload.decision_reason
    consultation = _consultation_or_404(session, nomination.consultation_id)
    _event(
        session,
        consultation=consultation,
        event_type="faq_marking_decided",
        actor=actor,
        reason=payload.decision_reason,
        payload={
            "nomination_id": nomination.id,
            "status": payload.status,
            "before_value": {"status": "pending"},
            "after_value": {"status": payload.status},
        },
    )
    session.flush()
    return _nomination_view(nomination)


def create_privacy_request(
    session: Session,
    *,
    actor: CurrentUser,
    payload,
    identity: InternalClient | None = None,
) -> dict[str, Any]:
    consultation = _load_for_actor(session, payload.consultation_id, actor)
    if not _is_public(consultation):
        raise AppError(ErrorCode.CONFLICT, "只有已办结且公开的咨询可以申请打码或转受限")
    existing = session.scalar(
        select(func.count())
        .select_from(models.PrivacyRequest)
        .where(
            models.PrivacyRequest.consultation_id == consultation.id,
            models.PrivacyRequest.status == "pending",
        )
    )
    if existing:
        raise AppError(ErrorCode.CONFLICT, "该咨询已有待审批的隐私申请")
    request = models.PrivacyRequest(
        consultation_id=consultation.id,
        requester_id=actor.id,
        requester_role=actor.role,
        request_type=payload.request_type,
        reason=payload.reason,
    )
    session.add(request)
    session.flush()
    return _privacy_view(
        request, _privacy_requester_name(identity, request.requester_id)
    )


def _privacy_view(
    row: models.PrivacyRequest, requester_name: str | None = None
) -> dict[str, Any]:
    return {
        "id": row.id,
        "consultation_id": row.consultation_id,
        "requester_id": row.requester_id,
        "requester_name": requester_name,
        "requester_role": row.requester_role,
        "request_type": row.request_type,
        "reason": row.reason,
        "status": row.status,
        "decided_by": row.decided_by,
        "decided_at": _iso(row.decided_at),
        "decision_reason": row.decision_reason,
        "created_at": _iso(row.created_at),
    }


def list_privacy_requests(
    session: Session,
    *,
    actor: CurrentUser,
    params: PageParams,
    status: str | None = None,
    consultation_id: int | None = None,
    identity: InternalClient | None = None,
) -> dict[str, Any]:
    if status and status not in models.PRIVACY_STATUSES:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "状态取值不合法",
            field_errors={"status": "取值不合法"},
        )
    query = select(models.PrivacyRequest)
    if actor.role != "admin":
        query = query.where(models.PrivacyRequest.requester_id == actor.id)
    if consultation_id is not None:
        query = query.where(models.PrivacyRequest.consultation_id == consultation_id)
    if status:
        query = query.where(models.PrivacyRequest.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(
        session.scalars(
            query.order_by(models.PrivacyRequest.id.desc())
            .offset(params.offset)
            .limit(params.limit)
        )
    )
    names = _privacy_requester_names(identity, [row.requester_id for row in rows])
    return build_page(
        [_privacy_view(row, names.get(row.requester_id)) for row in rows], params, total
    )


def withdraw_privacy_request(
    session: Session,
    *,
    actor: CurrentUser,
    request_id: int,
    identity: InternalClient | None = None,
) -> dict[str, Any]:
    """申请人撤回待审批申请：保留记录与时间线，释放再次申请入口。"""

    request = session.scalars(
        select(models.PrivacyRequest)
        .where(models.PrivacyRequest.id == request_id)
        .with_for_update()
    ).one_or_none()
    # 非申请人按不存在处理，避免枚举他人在途申请。
    if request is None or request.requester_id != actor.id:
        raise AppError(ErrorCode.NOT_FOUND, "申请不存在")
    if request.status != "pending":
        raise AppError(ErrorCode.CONFLICT, "只有待审批的隐私申请可以撤回")
    consultation = _consultation_or_404(session, request.consultation_id)
    request.status = "withdrawn"
    request.decided_at = _now()
    request.decision_reason = "申请人主动撤回申请"
    _event(
        session,
        consultation=consultation,
        event_type="privacy_withdrawn",
        actor=actor,
        reason="申请人主动撤回申请",
        public_body="隐私处理申请已撤回",
        payload={
            "request_id": request.id,
            "request_type": request.request_type,
        },
    )
    session.flush()
    return _privacy_view(
        request, _privacy_requester_name(identity, request.requester_id)
    )


def _public_progress_events(
    session: Session, consultation_id: int, *, for_update: bool = False
) -> list[models.TimelineEvent]:
    query = (
        select(models.TimelineEvent)
        .where(
            models.TimelineEvent.consultation_id == consultation_id,
            models.TimelineEvent.event_type == "progress",
            models.TimelineEvent.visibility == "public",
        )
        .order_by(models.TimelineEvent.id)
    )
    if for_update:
        query = query.with_for_update()
    return list(session.scalars(query))


def _suggest_public_redaction(text: str | None) -> tuple[str, str]:
    current = text or ""
    return current, _suggest_redacted_text(current, sensitive.detect_sensitive(current))


def privacy_redaction_preview(
    session: Session, *, actor: CurrentUser, request_id: int
) -> dict[str, Any]:
    """管理员批准打码前预览：返回公开正文、阶段进展与最终答复的当前值与建议遮挡文本。"""

    _require_admin(actor, "只有学校管理员可以查看隐私申请打码预览")
    request = session.get(models.PrivacyRequest, request_id)
    if request is None:
        raise AppError(ErrorCode.NOT_FOUND, "申请不存在")
    if request.request_type != "redact":
        raise AppError(ErrorCode.CONFLICT, "该申请不是打码申请")
    consultation = _consultation_or_404(session, request.consultation_id)
    content_current, content_suggested = _suggest_public_redaction(
        consultation.public_content
    )
    progress_items = []
    for event in _public_progress_events(session, consultation.id):
        current, suggested = _suggest_public_redaction(event.public_body)
        progress_items.append(
            {"event_id": event.id, "current": current, "suggested": suggested}
        )
    final_reply = None
    if consultation.final_reply is not None:
        current, suggested = _suggest_public_redaction(consultation.final_reply)
        final_reply = {"current": current, "suggested": suggested}
    return {
        "request_id": request.id,
        "consultation_id": consultation.id,
        "public_content": {"current": content_current, "suggested": content_suggested},
        "progress_events": progress_items,
        "final_reply": final_reply,
    }


def _apply_privacy_public_redaction(
    session: Session, consultation: models.Consultation, payload
) -> dict[str, Any]:
    """批准打码时同步处理公开阶段进展与最终答复；未显式提供时按识别规则自动遮挡。"""

    progress_rows = _public_progress_events(session, consultation.id, for_update=True)
    allowed_progress = {row.id: row for row in progress_rows}
    provided_progress = payload.redacted_progress or {}
    invalid_ids = [event_id for event_id in provided_progress if event_id not in allowed_progress]
    if invalid_ids:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "遮挡后的公开阶段进展包含不属于该咨询的事件",
            field_errors={"redacted_progress": "事件 ID 不属于该咨询的公开阶段进展"},
        )
    progress_before: list[dict[str, Any]] = []
    progress_after: list[dict[str, Any]] = []
    changed_progress_ids: list[int] = []
    for row in progress_rows:
        before = row.public_body or ""
        if row.id in provided_progress:
            after = provided_progress[row.id].strip()
        else:
            _, after = _suggest_public_redaction(before)
        if not after:
            raise AppError(
                ErrorCode.VALIDATION_FAILED,
                "遮挡后的公开阶段进展不能为空",
                field_errors={f"redacted_progress.{row.id}": "不能为空"},
            )
        if after != before:
            row.public_body = after
            progress_before.append({"event_id": row.id, "text": before})
            progress_after.append({"event_id": row.id, "text": after})
            changed_progress_ids.append(row.id)

    final_before = consultation.final_reply
    final_after = final_before
    final_reply_changed = False
    if final_before is None and payload.redacted_final_reply is not None:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "当前咨询没有最终答复",
            field_errors={"redacted_final_reply": "没有可更新的最终答复"},
        )
    if final_before is not None:
        if payload.redacted_final_reply is not None:
            final_after = payload.redacted_final_reply.strip()
        else:
            _, final_after = _suggest_public_redaction(final_before)
        if not final_after:
            raise AppError(
                ErrorCode.VALIDATION_FAILED,
                "遮挡后的最终答复不能为空",
                field_errors={"redacted_final_reply": "不能为空"},
            )
        if final_after != final_before:
            consultation.final_reply = final_after
            final_reply_changed = True
            reply_events = list(
                session.scalars(
                    select(models.TimelineEvent)
                    .where(
                        models.TimelineEvent.consultation_id == consultation.id,
                        models.TimelineEvent.event_type == "final_reply",
                        models.TimelineEvent.visibility == "public",
                    )
                    .with_for_update()
                )
            )
            matching = [event for event in reply_events if event.public_body == final_before]
            for event in matching or reply_events[-1:]:
                event.public_body = final_after

    return {
        "progress_before": progress_before,
        "progress_after": progress_after,
        "changed_progress_ids": changed_progress_ids,
        "final_reply_before": final_before,
        "final_reply_after": final_after,
        "final_reply_changed": final_reply_changed,
    }


def decide_privacy_request(
    session: Session,
    *,
    actor: CurrentUser,
    request_id: int,
    payload,
    identity: InternalClient | None = None,
) -> dict[str, Any]:
    if actor.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只有学校管理员可以审批隐私申请")
    request = session.scalars(
        select(models.PrivacyRequest).where(models.PrivacyRequest.id == request_id).with_for_update()
    ).one_or_none()
    if request is None:
        raise AppError(ErrorCode.NOT_FOUND, "申请不存在")
    if request.status != "pending":
        raise AppError(ErrorCode.CONFLICT, "该申请已处理")
    consultation = _consultation_or_404(session, request.consultation_id, for_update=True)
    action = "none"
    before_visibility = consultation.visibility
    event_payload: dict[str, Any] = {
        "request_id": request.id,
        "request_type": request.request_type,
        "status": payload.status,
    }
    if payload.status == "approved":
        if request.request_type == "redact":
            if not payload.redacted_content:
                raise AppError(
                    ErrorCode.VALIDATION_FAILED,
                    "批准打码时必须提供遮挡后的公开版本正文",
                    field_errors={"redacted_content": "缺少遮挡后的正文"},
                )
            before_public = consultation.public_content or ""
            consultation.public_content = payload.redacted_content.strip()
            consultation.redacted_at = _now()
            redaction = _apply_privacy_public_redaction(session, consultation, payload)
            action = "replaced"
            _supersede_consultation_findings(
                session,
                consultation.id,
                reason="已通过人工隐私申请处理，自动提示失效",
                source_type="public_content",
            )
            for event_id in redaction["changed_progress_ids"]:
                _supersede_pending_findings(
                    session,
                    consultation.id,
                    source_type="timeline_event",
                    source_id=event_id,
                    reason="已通过人工隐私申请处理，自动提示失效",
                )
            if redaction["final_reply_changed"]:
                _supersede_consultation_findings(
                    session,
                    consultation.id,
                    reason="已通过人工隐私申请处理，自动提示失效",
                    source_type="final_reply",
                )
            event_payload["before_value"] = {
                "public_content": before_public,
                "progress_events": redaction["progress_before"],
                "final_reply": redaction["final_reply_before"],
            }
            event_payload["after_value"] = {
                "public_content": consultation.public_content,
                "progress_events": redaction["progress_after"],
                "final_reply": redaction["final_reply_after"],
            }
        else:
            event_payload["before_value"] = {"visibility": before_visibility}
            event_payload["after_value"] = {"visibility": "restricted"}
            consultation.visibility = "restricted"
            action = "retracted"
            _supersede_consultation_findings(
                session,
                consultation.id,
                reason="已通过人工隐私申请转为受限可见，自动提示失效",
            )
        _bump(consultation)
    else:
        event_payload["before_value"] = {"status": "pending"}
        event_payload["after_value"] = {"status": payload.status}
    request.status = payload.status
    request.decided_by = actor.id
    request.decided_at = _now()
    request.decision_reason = payload.decision_reason
    _event(
        session,
        consultation=consultation,
        event_type="privacy_decided",
        actor=actor,
        reason=payload.decision_reason,
        public_body=(
            "隐私处理申请已通过" if payload.status == "approved" else "隐私处理申请已驳回"
        ),
        payload=event_payload,
    )
    _outbox(
        session,
        event_type="consultation.privacy_decided.v1",
        consultation=consultation,
        payload={
            "request_id": request.id,
            "request_type": request.request_type,
            "decision_status": payload.status,
            "requester_id": request.requester_id,
            "requester_role": request.requester_role,
        },
    )
    if action != "none":
        _outbox(
            session,
            event_type="consultation.publication.changed.v1",
            consultation=consultation,
            payload={"action": action, "request_id": request.id},
        )
    session.flush()
    return {
        "request": _privacy_view(
            request, _privacy_requester_name(identity, request.requester_id)
        ),
        "publication_action": action,
    }


# ---------------------------------------------------------------- 敏感信息提示管理（仅管理员）


def _finding_for_update(session: Session, finding_id: int) -> models.SensitiveFinding:
    row = session.scalars(
        select(models.SensitiveFinding)
        .where(models.SensitiveFinding.id == finding_id)
        .with_for_update()
    ).one_or_none()
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, "敏感信息提示不存在")
    if row.status != "pending":
        raise AppError(ErrorCode.CONFLICT, "该提示已处理")
    return row


def _require_admin(actor: CurrentUser, message: str) -> None:
    if actor.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN_ROLE, message)


def list_sensitive_findings(
    session: Session,
    *,
    actor: CurrentUser,
    params: PageParams,
    status: str | None = None,
) -> dict[str, Any]:
    _require_admin(actor, "只有学校管理员可以查看敏感信息提示")
    query = select(models.SensitiveFinding)
    if status:
        if status not in models.SENSITIVE_STATUSES:
            raise AppError(
                ErrorCode.VALIDATION_FAILED,
                "状态取值不合法",
                field_errors={"status": "取值不合法"},
            )
        query = query.where(models.SensitiveFinding.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(models.SensitiveFinding.id.desc())
        .offset(params.offset)
        .limit(params.limit)
    )
    return build_page([_finding_view(session, row) for row in rows], params, total)


def _linked_contact_record(
    session: Session,
    consultation_id: int,
    event: models.TimelineEvent,
    before_text: str,
) -> models.ContactRecord | None:
    record_id = (event.payload or {}).get("contact_record_id")
    if isinstance(record_id, int):
        record = session.scalars(
            select(models.ContactRecord)
            .where(
                models.ContactRecord.id == record_id,
                models.ContactRecord.consultation_id == consultation_id,
            )
            .with_for_update()
        ).one_or_none()
        if record is not None:
            return record
    if not before_text:
        return None
    return session.scalars(
        select(models.ContactRecord)
        .where(
            models.ContactRecord.consultation_id == consultation_id,
            models.ContactRecord.is_public.is_(True),
            or_(
                models.ContactRecord.result == before_text,
                models.ContactRecord.public_result == before_text,
            ),
        )
        .order_by(models.ContactRecord.id.desc())
        .with_for_update()
    ).first()


def _linked_evaluation(
    session: Session,
    consultation_id: int,
    event: models.TimelineEvent,
    before_text: str,
) -> models.Evaluation | None:
    evaluation_id = (event.payload or {}).get("evaluation_id")
    if isinstance(evaluation_id, int):
        evaluation = session.scalars(
            select(models.Evaluation)
            .where(
                models.Evaluation.id == evaluation_id,
                models.Evaluation.consultation_id == consultation_id,
            )
            .with_for_update()
        ).one_or_none()
        if evaluation is not None:
            return evaluation
    if not before_text:
        return None
    return session.scalars(
        select(models.Evaluation)
        .where(
            models.Evaluation.consultation_id == consultation_id,
            models.Evaluation.is_public.is_(True),
            or_(
                models.Evaluation.comment == before_text,
                models.Evaluation.public_comment == before_text,
            ),
        )
        .order_by(models.Evaluation.id.desc())
        .with_for_update()
    ).first()


def _apply_finding_public_text(
    session: Session,
    consultation: models.Consultation,
    row: models.SensitiveFinding,
    new_text: str,
) -> str:
    """把新的公开文本写回提示对应的公开版本，返回修改前公开文本；内部原文不动。"""

    if row.source_type == "public_content":
        before = consultation.public_content or ""
        consultation.public_content = new_text
        consultation.redacted_at = _now()
        return before
    if row.source_type == "timeline_event":
        event = (
            session.scalars(
                select(models.TimelineEvent)
                .where(
                    models.TimelineEvent.id == row.source_id,
                    models.TimelineEvent.consultation_id == consultation.id,
                )
                .with_for_update()
            ).one_or_none()
            if row.source_id is not None
            else None
        )
        if event is None:
            raise AppError(ErrorCode.CONFLICT, "提示对应的公开内容已不存在")
        if event.visibility != "public":
            raise AppError(ErrorCode.CONFLICT, "提示对应的内容不是公开版本，不能打码")
        before = event.public_body or ""
        event.public_body = new_text
        consultation.redacted_at = _now()
        if event.event_type == "contact_record":
            record = _linked_contact_record(session, consultation.id, event, before)
            if record is None:
                raise AppError(ErrorCode.CONFLICT, "提示对应的公开联系记录已不存在")
            record.public_result = new_text
        elif event.event_type in ("evaluation", "evaluation_follow_up"):
            evaluation = _linked_evaluation(session, consultation.id, event, before)
            if evaluation is None:
                raise AppError(ErrorCode.CONFLICT, "提示对应的公开评价已不存在")
            evaluation.public_comment = new_text
        return before
    # final_reply：同时更新咨询最终答复与对应公开事件，原始答复保留在事件 body 中。
    if not consultation.final_reply:
        raise AppError(ErrorCode.CONFLICT, "提示对应的最终答复已不存在")
    before = consultation.final_reply
    event = (
        session.scalars(
            select(models.TimelineEvent)
            .where(
                models.TimelineEvent.id == row.source_id,
                models.TimelineEvent.consultation_id == consultation.id,
            )
            .with_for_update()
        ).one_or_none()
        if row.source_id is not None
        else None
    )
    if event is None:
        event = session.scalars(
            select(models.TimelineEvent)
            .where(
                models.TimelineEvent.consultation_id == consultation.id,
                models.TimelineEvent.event_type == "final_reply",
            )
            .order_by(models.TimelineEvent.id.desc())
            .with_for_update()
        ).first()
    consultation.final_reply = new_text
    consultation.redacted_at = _now()
    if event is not None:
        event.public_body = new_text
    return before


def redact_sensitive_finding(
    session: Session, *, actor: CurrentUser, finding_id: int, payload
) -> dict[str, Any]:
    """管理员人工确认打码：只替换对应公开版本，保留内部原文与前后值。"""

    _require_admin(actor, "只有学校管理员可以确认打码")
    row = _finding_for_update(session, finding_id)
    consultation = _consultation_or_404(session, row.consultation_id, for_update=True)
    before_text = _apply_finding_public_text(session, consultation, row, payload.redacted_content)

    row.status = "resolved"
    row.resolution_action = "redact"
    row.resolved_by = actor.id
    row.resolved_at = _now()
    row.resolution_reason = payload.reason
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="privacy_decided",
        actor=actor,
        reason=payload.reason,
        public_body="管理员已确认对公开内容进行打码处理",
        payload={
            "finding_id": row.id,
            "action": "redact",
            "source_type": row.source_type,
            "source_id": row.source_id,
            "before_value": {"public_text": before_text},
            "after_value": {"public_text": payload.redacted_content},
        },
    )
    _publication_changed(
        session,
        consultation,
        payload={
            "action": "replaced",
            "finding_id": row.id,
            "source_type": row.source_type,
            "source_id": row.source_id,
        },
    )
    _privacy_notification(session, consultation, reason=payload.reason, decision="redact", finding_id=row.id)
    session.flush()
    return {"finding": _finding_view(session, row), "publication_action": "replaced"}


def update_sensitive_finding_public_text(
    session: Session, *, actor: CurrentUser, finding_id: int, payload
) -> dict[str, Any]:
    """确认处理后再次修改当前公开文本；内部原文不动，并保留前后值与原因。"""

    _require_admin(actor, "只有学校管理员可以修改公开文本")
    row = session.scalars(
        select(models.SensitiveFinding)
        .where(models.SensitiveFinding.id == finding_id)
        .with_for_update()
    ).one_or_none()
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, "敏感信息提示不存在")
    if row.status == "superseded":
        raise AppError(ErrorCode.CONFLICT, "该提示已失效，不能修改对应公开文本")
    consultation = _consultation_or_404(session, row.consultation_id, for_update=True)
    before_text = _apply_finding_public_text(session, consultation, row, payload.public_text)
    if row.status in ("pending", "ignored"):
        row.status = "resolved"
        row.resolution_action = "redact"
        row.resolved_by = actor.id
        row.resolved_at = _now()
        row.resolution_reason = payload.reason
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="privacy_decided",
        actor=actor,
        reason=payload.reason,
        public_body="管理员已修改公开内容",
        payload={
            "finding_id": row.id,
            "action": "edit_public_text",
            "source_type": row.source_type,
            "source_id": row.source_id,
            "before_value": {"public_text": before_text},
            "after_value": {"public_text": payload.public_text},
        },
    )
    _publication_changed(
        session,
        consultation,
        payload={
            "action": "replaced",
            "finding_id": row.id,
            "source_type": row.source_type,
            "source_id": row.source_id,
        },
    )
    _privacy_notification(session, consultation, reason=payload.reason, decision="redact", finding_id=row.id)
    session.flush()
    return {"finding": _finding_view(session, row), "publication_action": "replaced"}


def restrict_sensitive_finding(
    session: Session, *, actor: CurrentUser, finding_id: int, payload
) -> dict[str, Any]:
    """管理员人工确认转受限可见：咨询移出公开厅并保留原因与前后值。"""

    _require_admin(actor, "只有学校管理员可以转为受限可见")
    row = _finding_for_update(session, finding_id)
    consultation = _consultation_or_404(session, row.consultation_id, for_update=True)
    before_visibility = consultation.visibility
    consultation.visibility = "restricted"
    row.status = "resolved"
    row.resolution_action = "restrict"
    row.resolved_by = actor.id
    row.resolved_at = _now()
    row.resolution_reason = payload.reason
    _supersede_consultation_findings(
        session,
        consultation.id,
        reason="咨询已转为受限可见，其余提示自动失效",
        exclude_id=row.id,
    )
    _bump(consultation)
    _event(
        session,
        consultation=consultation,
        event_type="privacy_decided",
        actor=actor,
        reason=payload.reason,
        public_body="管理员已将咨询调整为受限可见",
        payload={
            "finding_id": row.id,
            "action": "restrict",
            "before_value": {"visibility": before_visibility},
            "after_value": {"visibility": "restricted"},
        },
    )
    _publication_changed(
        session, consultation, payload={"action": "retracted", "finding_id": row.id}
    )
    _privacy_notification(
        session, consultation, reason=payload.reason, decision="restrict", finding_id=row.id
    )
    session.flush()
    return {"finding": _finding_view(session, row), "publication_action": "retracted"}


def ignore_sensitive_finding(
    session: Session, *, actor: CurrentUser, finding_id: int, payload
) -> dict[str, Any]:
    """管理员忽略提示：记录原因，不修改任何公开版本或可见范围。"""

    _require_admin(actor, "只有学校管理员可以忽略敏感信息提示")
    row = _finding_for_update(session, finding_id)
    consultation = _consultation_or_404(session, row.consultation_id)
    row.status = "ignored"
    row.resolution_action = "ignore"
    row.resolved_by = actor.id
    row.resolved_at = _now()
    row.resolution_reason = payload.reason
    _event(
        session,
        consultation=consultation,
        event_type="privacy_decided",
        actor=actor,
        reason=payload.reason,
        payload={
            "finding_id": row.id,
            "action": "ignore",
            "before_value": {"status": "pending"},
            "after_value": {"status": "ignored"},
        },
    )
    session.flush()
    return {"finding": _finding_view(session, row), "publication_action": "none"}
