"""通知 worker：扫描阶段超时、生成督办任务、消费 outbox、重试站内消息。

同一周期里先扫描 due、处理到期任务，再消费 consultation 的 outbox。所有跨服务写调用都是
幂等的：consultation 的督办去重键和 notification 的消息／任务唯一键共同保证重复扫描、
重试或至少一次投递都不会重复产生督办或消息。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from notification_service import models
from notification_service.config import Settings, get_settings
from notification_service.db import get_database
from se_course_common.errors import AppError, ErrorCode
from se_course_common.internal import InternalClient

logger = logging.getLogger(__name__)

SUPERVISION_TASK = "supervision_timeout"
CLOSED_EVENT_TYPES = frozenset(
    {"consultation.replied.v1", "consultation.closed.v1"}
)
PRIVACY_DECIDED_EVENT = "consultation.privacy_decided.v1"
PUBLICATION_CHANGED_EVENT = "consultation.publication.changed.v1"
MAX_ERROR_LENGTH = 1000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_at(value: datetime | None) -> datetime:
    value = value or _now()
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _error_text(exc: Exception) -> str:
    if isinstance(exc, AppError):
        return exc.message[:MAX_ERROR_LENGTH]
    if isinstance(exc, (KeyError, TypeError, ValueError)):
        return f"{exc.__class__.__name__}: {str(exc)}"[:MAX_ERROR_LENGTH]
    return exc.__class__.__name__


def _retry_delay(attempts: int, base_seconds: int) -> int:
    """指数退避，封顶 1 小时；attempts 从 1 开始计。"""

    exponent = max(attempts - 1, 0)
    return min(3600, base_seconds * (2**exponent))


def _sync_ai_publication(
    ai: InternalClient, *, event_id: int, payload: dict[str, Any]
) -> None:
    """把咨询公开版本变更同步到 ai-service 检索索引；失败时保留事件待重试。"""

    public = (
        payload.get("action") in ("published", "replaced", "rectification")
        and payload.get("status") == "closed"
        and payload.get("visibility") == "public"
    )
    body: dict[str, Any] = {
        "event_id": f"outbox-{event_id}",
        "action": "upsert" if public else "invalidate",
        "consultation_id": str(payload.get("consultation_id") or ""),
        "version": int(payload.get("row_version") or 1),
        "unit_name": str(payload.get("unit_name") or ""),
        "question_text": str(payload.get("public_question") or ""),
        "reply_text": str(payload.get("public_reply") or ""),
        "published_at": payload.get("published_at"),
        "source_url": f"/public/{payload.get('consultation_id')}" if public else "",
    }
    if public:
        body["doc_type"] = "corrected_reply"
    ai.post_json("/internal/ai/index/publication-changed", body, expected_status=(200,))


def _record_scan(
    session: Session,
    *,
    at: datetime,
    status: str,
    due_count: int,
    new_task_count: int,
    error: str | None = None,
) -> None:
    session.add(
        models.DeadlineScan(
            scanned_at=at,
            status=status,
            due_count=due_count,
            new_task_count=new_task_count,
            error=error,
            finished_at=_now(),
        )
    )
    session.commit()


def _scan_due(
    session: Session,
    consultation: InternalClient,
    *,
    at: datetime,
    limit: int,
) -> tuple[int, int]:
    due_count = 0
    new_task_count = 0
    after_id = 0
    while True:
        data = consultation.get_json(
            "/internal/consultations/due",
            params={
                "at": at.isoformat(),
                "limit": limit,
                "after_id": after_id,
            },
        )
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "超时清单响应格式不正确")

        for item in items:
            if not isinstance(item, dict):
                raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "超时清单条目格式不正确")
            try:
                consultation_id = int(item["consultation_id"])
                rule_version = int(item["rule_version"])
                stage_no = int(item["stage_no"])
            except (KeyError, TypeError, ValueError) as exc:
                raise AppError(
                    ErrorCode.SERVICE_UNAVAILABLE, "超时清单缺少阶段标识"
                ) from exc
            if consultation_id <= after_id:
                raise AppError(
                    ErrorCode.SERVICE_UNAVAILABLE, "超时清单游标未前进"
                )
            dedup_key = f"supervision:{consultation_id}:{rule_version}:{stage_no}"
            statement = (
                pg_insert(models.DispatchTask)
                .values(
                    task_type=SUPERVISION_TASK,
                    dedup_key=dedup_key,
                    consultation_id=consultation_id,
                    payload=item,
                    status="pending",
                    attempts=0,
                    next_attempt_at=at,
                )
                .on_conflict_do_nothing(index_elements=[models.DispatchTask.dedup_key])
                .returning(models.DispatchTask.id)
            )
            inserted = session.execute(statement).scalar_one_or_none()
            if inserted is not None:
                new_task_count += 1
            after_id = consultation_id
            due_count += 1
        # 每页单独提交，避免长事务；重复扫描由任务唯一键去重。
        session.commit()
        if len(items) < limit:
            return due_count, new_task_count


def _mark_task_done(session: Session, *, task_id: int, at: datetime) -> None:
    task = session.get(models.DispatchTask, task_id)
    if task is None or task.status == "done":
        return
    task.attempts += 1
    task.last_attempt_at = at
    task.status = "done"
    task.completed_at = _now()
    task.last_error = None
    session.commit()


def _mark_task_failed(
    session: Session,
    *,
    task_id: int,
    at: datetime,
    exc: Exception,
    max_attempts: int,
    base_backoff_seconds: int,
) -> None:
    task = session.get(models.DispatchTask, task_id)
    if task is None:
        return
    task.attempts += 1
    task.last_attempt_at = at
    task.last_error = _error_text(exc)
    if task.attempts >= max_attempts:
        task.status = "failed"
        task.next_attempt_at = at
    else:
        task.status = "pending"
        task.next_attempt_at = at + timedelta(
            seconds=_retry_delay(task.attempts, base_backoff_seconds)
        )
    session.commit()


def _insert_message(
    session: Session,
    *,
    recipient_user_id: int,
    recipient_role: str,
    message_type: str,
    consultation_id: int,
    supervision_id: int | None,
    title: str,
    body: str,
    dedup_key: str,
) -> None:
    statement = (
        pg_insert(models.Message)
        .values(
            recipient_user_id=recipient_user_id,
            recipient_role=recipient_role,
            message_type=message_type,
            consultation_id=consultation_id,
            supervision_id=supervision_id,
            title=title,
            body=body,
            dedup_key=dedup_key,
        )
        .on_conflict_do_nothing(index_elements=[models.Message.dedup_key])
    )
    session.execute(statement)


def _process_task(
    session: Session,
    *,
    task_id: int,
    consultation: InternalClient,
    identity: InternalClient,
    at: datetime,
    settings: Settings,
) -> tuple[bool, bool]:
    """处理一个督办通知任务，返回 (是否成功完成, 是否新建了督办)。"""

    task = session.get(models.DispatchTask, task_id)
    if task is None or task.status != "pending":
        return False, False
    try:
        if task.task_type != SUPERVISION_TASK:
            raise ValueError(f"未知任务类型 {task.task_type}")
        payload: dict[str, Any] = dict(task.payload or {})
        consultation_id = int(payload["consultation_id"])
        stage_no = int(payload["stage_no"])
        rule_version = int(payload["rule_version"])
        handler_id = payload.get("claimed_by")

        result = consultation.request(
            "POST",
            "/internal/supervisions",
            json={
                "consultation_id": consultation_id,
                "stage_no": stage_no,
                "rule_version": rule_version,
                "at": at.isoformat(),
            },
            expected_status=(200, 201, 404, 409),
        )
        if not isinstance(result, dict):
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "自动督办响应格式不正确")
        if result.get("code") in ("CONFLICT", "NOT_FOUND"):
            # 阶段已前进、已办结／取消或咨询已不存在：这是过期任务，不重试也不发消息。
            _mark_task_done(session, task_id=task_id, at=at)
            return True, False
        if "supervision_id" not in result:
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "自动督办响应缺少督办 ID")

        supervision_id = int(result["supervision_id"])
        created = bool(result.get("created"))

        admin_data = identity.get_json("/internal/users/admins")
        admins = admin_data.get("items") if isinstance(admin_data, dict) else None
        if not isinstance(admins, list):
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "管理员列表响应格式不正确")

        base_key = f"supervision:{consultation_id}:{rule_version}:{stage_no}"
        if isinstance(handler_id, int) and handler_id > 0:
            _insert_message(
                session,
                recipient_user_id=handler_id,
                recipient_role="staff",
                message_type="supervision_timeout",
                consultation_id=consultation_id,
                supervision_id=supervision_id,
                title="阶段超时督办",
                body=(
                    f"咨询 #{consultation_id} 当前办理阶段已超过时限，"
                    "已自动转入督办，请尽快处理。"
                ),
                dedup_key=f"{base_key}:handler:{handler_id}",
            )
        for admin in admins:
            if not isinstance(admin, dict):
                continue
            admin_id = int(admin["user_id"])
            _insert_message(
                session,
                recipient_user_id=admin_id,
                recipient_role="admin",
                message_type="supervision_timeout",
                consultation_id=consultation_id,
                supervision_id=supervision_id,
                title="出现超时督办",
                body=(
                    f"咨询 #{consultation_id} 当前办理阶段已超过时限并自动督办，"
                    "请关注办理进度。"
                ),
                dedup_key=f"{base_key}:admin:{admin_id}",
            )

        task = session.get(models.DispatchTask, task_id)
        if task is not None:
            task.attempts += 1
            task.last_attempt_at = at
            task.status = "done"
            task.completed_at = _now()
            task.last_error = None
        session.commit()
        return True, created
    except Exception as exc:  # noqa: BLE001 - 任务失败需记录并交给退避重试
        session.rollback()
        _mark_task_failed(
            session,
            task_id=task_id,
            at=at,
            exc=exc,
            max_attempts=settings.worker_max_attempts,
            base_backoff_seconds=settings.worker_base_backoff_seconds,
        )
        return False, False


def _process_tasks(
    session: Session,
    *,
    consultation: InternalClient,
    identity: InternalClient,
    at: datetime,
    settings: Settings,
) -> dict[str, int]:
    tasks = list(
        session.scalars(
            select(models.DispatchTask)
            .where(
                models.DispatchTask.status == "pending",
                models.DispatchTask.next_attempt_at <= at,
                models.DispatchTask.attempts < settings.worker_max_attempts,
            )
            .order_by(models.DispatchTask.id.asc())
            .limit(settings.worker_batch_size)
        )
    )
    done = 0
    failed = 0
    supervised = 0
    for task in tasks:
        ok, created = _process_task(
            session,
            task_id=task.id,
            consultation=consultation,
            identity=identity,
            at=at,
            settings=settings,
        )
        if ok:
            done += 1
        else:
            failed += 1
        if created:
            supervised += 1
    pending = (
        session.scalar(
            select(func.count())
            .select_from(models.DispatchTask)
            .where(models.DispatchTask.status == "pending")
        )
        or 0
    )
    return {
        "tasks_done": done,
        "tasks_failed": failed,
        "tasks_pending": pending,
        "supervised_count": supervised,
    }


def _process_outbox(
    session: Session,
    *,
    consultation: InternalClient,
    at: datetime,
    limit: int,
    ai: InternalClient | None = None,
) -> int:
    data = consultation.get_json(
        "/internal/outbox/events", params={"limit": limit}
    )
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "outbox 响应格式不正确")

    acked = 0
    for event in items:
        if not isinstance(event, dict):
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "outbox 条目格式不正确")
        event_id = int(event["id"])
        event_type = str(event["event_type"])
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        already = session.get(models.ProcessedEvent, event_id)
        if already is None:
            if (
                event_type in CLOSED_EVENT_TYPES
                and payload.get("status") == "closed"
                and payload.get("student_id") is not None
            ):
                consultation_id = int(
                    payload.get("consultation_id") or event.get("aggregate_id")
                )
                student_id = int(payload["student_id"])
                closed_key = payload.get("closed_at") or f"event-{event_id}"
                _insert_message(
                    session,
                    recipient_user_id=student_id,
                    recipient_role="student",
                    message_type="consultation_closed",
                    consultation_id=consultation_id,
                    supervision_id=None,
                    title="咨询已办结",
                    body=(
                        f"你提交的咨询 #{consultation_id} 已办结，"
                        "可前往“我的咨询”查看。"
                    ),
                    dedup_key=f"consultation-closed:{consultation_id}:{closed_key}",
                )
            elif (
                event_type == PRIVACY_DECIDED_EVENT
                and payload.get("requester_id") is not None
                and payload.get("decision_status") in ("approved", "rejected")
            ):
                consultation_id = int(
                    payload.get("consultation_id") or event.get("aggregate_id")
                )
                requester_id = int(payload["requester_id"])
                requester_role = str(payload.get("requester_role") or "student")
                request_id = payload.get("request_id") or event_id
                approved = payload["decision_status"] == "approved"
                type_label = (
                    "申请打码"
                    if payload.get("request_type") == "redact"
                    else "转为受限可见"
                )
                _insert_message(
                    session,
                    recipient_user_id=requester_id,
                    recipient_role=requester_role,
                    message_type="privacy_decided",
                    consultation_id=consultation_id,
                    supervision_id=None,
                    title="隐私申请已通过" if approved else "隐私申请已驳回",
                    body=(
                        f"你对咨询 #{consultation_id} 的{type_label}申请"
                        f"{'已通过' if approved else '已被驳回'}，"
                        "可前往咨询详情查看审批意见。"
                    ),
                    dedup_key=f"privacy-decided:{request_id}",
                )
            elif event_type == PUBLICATION_CHANGED_EVENT and ai is not None:
                _sync_ai_publication(ai, event_id=event_id, payload=payload)
            session.execute(
                pg_insert(models.ProcessedEvent)
                .values(event_id=event_id, event_type=event_type)
                .on_conflict_do_nothing(index_elements=[models.ProcessedEvent.event_id])
            )
            # 消息与 processed_events 先提交；之后确认 outbox，避免确认后消息丢失。
            session.commit()

        try:
            consultation.post_json(
                f"/internal/outbox/events/{event_id}/ack",
                {},
                expected_status=(200,),
            )
        except AppError as exc:
            logger.warning("outbox 事件 %s 确认失败，下一轮重试：%s", event_id, exc.message)
            continue
        acked += 1
    return acked


def run_cycle(
    session: Session,
    *,
    consultation: InternalClient,
    identity: InternalClient,
    at: datetime | None = None,
    settings: Settings | None = None,
    ai: InternalClient | None = None,
) -> dict[str, Any]:
    """执行一个完整周期；可被内部触发接口和后台线程共用。"""

    settings = settings or get_settings()
    at_utc = _normalize_at(at)
    try:
        due_count, new_task_count = _scan_due(
            session,
            consultation,
            at=at_utc,
            limit=settings.worker_batch_size,
        )
    except Exception as exc:
        session.rollback()
        try:
            _record_scan(
                session,
                at=at_utc,
                status="failed",
                due_count=0,
                new_task_count=0,
                error=_error_text(exc),
            )
        except Exception:  # noqa: BLE001 - 记录失败时保留原始异常
            logger.exception("记录超时扫描失败状态时再次失败")
        raise

    _record_scan(
        session,
        at=at_utc,
        status="completed",
        due_count=due_count,
        new_task_count=new_task_count,
    )
    task_result = _process_tasks(
        session,
        consultation=consultation,
        identity=identity,
        at=at_utc,
        settings=settings,
    )
    outbox_processed = _process_outbox(
        session,
        consultation=consultation,
        at=at_utc,
        limit=settings.worker_batch_size,
        ai=ai,
    )
    return {
        "at": _iso(at_utc),
        "due_count": due_count,
        "new_task_count": new_task_count,
        "outbox_processed": outbox_processed,
        **task_result,
    }


def _new_internal_clients(
    settings: Settings,
) -> tuple[InternalClient, InternalClient, InternalClient]:
    consultation = InternalClient(
        base_url=settings.consultation_base_url,
        internal_token=settings.internal_token,
        service_label="咨询办理服务",
    )
    identity = InternalClient(
        base_url=settings.identity_base_url,
        internal_token=settings.internal_token,
        service_label="身份服务",
    )
    ai = InternalClient(
        base_url=settings.ai_base_url,
        internal_token=settings.internal_token,
        service_label="智能问答服务",
    )
    return consultation, identity, ai


def run_background_cycle() -> None:
    """后台线程使用自己的数据库会话与 HTTP 客户端；任何异常只记录，不让线程退出。"""

    settings = get_settings()
    session = get_database().new_session()
    consultation, identity, ai = _new_internal_clients(settings)
    try:
        run_cycle(
            session,
            consultation=consultation,
            identity=identity,
            settings=settings,
            ai=ai,
        )
    except Exception:  # noqa: BLE001 - 后台循环必须持续运行并留下日志
        logger.exception("通知 worker 周期执行失败")
    finally:
        session.close()
        consultation.close()
        identity.close()
        ai.close()


class BackgroundWorker:
    """在服务生命周期内按间隔运行 worker；不阻塞 FastAPI 请求处理。"""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="notification-worker", daemon=True
        )
        self._thread.start()

    def _run(self) -> None:
        interval = get_settings().worker_interval_seconds
        while not self._stop.wait(interval):
            run_background_cycle()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=15)
            self._thread = None
