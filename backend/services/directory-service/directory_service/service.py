"""基础数据与目录服务的业务逻辑：单位、主题、关联、工作日历、时限设置与审计。

只有本模块写数据库；路由层只做参数与权限，便于用真实数据库直接测试规则。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from directory_service import models, schemas
from se_course_common.errors import AppError, ErrorCode
from se_course_common.pagination import PageParams, build_page
from se_course_common.request_context import get_request_id

BEIJING = timezone(timedelta(hours=8))
MAX_WINDOW_DAYS = 366

ACTION_CREATE = "create"
ACTION_UPDATE = "update"
ACTION_ENABLE = "enable"
ACTION_DISABLE = "disable"
ACTION_SET = "set"
ACTION_RESET = "reset"

ENTITY_UNIT = "unit"
ENTITY_TOPIC = "topic"
ENTITY_TOPIC_UNIT = "topic_unit"
ENTITY_CALENDAR = "calendar"
ENTITY_DEADLINE = "deadline"


def today_beijing() -> date:
    return datetime.now(BEIJING).date()


def default_is_workday(day: date) -> bool:
    """默认规则：周一至周五为工作日，周末为休息日。"""

    return day.weekday() < 5


# ---------------------------------------------------------------- 审计


def write_audit(
    session: Session,
    *,
    actor_id: int | None,
    entity_type: str,
    entity_id: int,
    action: str,
    reason: str,
    before: dict | None,
    after: dict | None,
) -> None:
    session.add(
        models.DirectoryAudit(
            actor_user_id=actor_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            reason=reason,
            before_value=before,
            after_value=after,
            request_id=get_request_id(),
        )
    )
    session.flush()


def list_audits(
    session: Session,
    *,
    params: PageParams,
    entity_type: str | None = None,
    entity_id: int | None = None,
) -> dict:
    query = select(models.DirectoryAudit)
    if entity_type is not None:
        query = query.where(models.DirectoryAudit.entity_type == entity_type)
    if entity_id is not None:
        query = query.where(models.DirectoryAudit.entity_id == entity_id)
    query = query.order_by(models.DirectoryAudit.id.desc())
    rows = session.scalars(query.offset(params.offset).limit(params.limit)).all()
    total = session.scalar(_count_of(query)) or 0
    return build_page([schemas.DirectoryAuditOut.model_validate(row) for row in rows], params, total)


def _count_of(query: Select) -> Select:
    return select(func.count()).select_from(query.order_by(None).subquery())


def unit_snapshot(unit: models.Unit) -> dict:
    return {
        "unit_id": unit.id,
        "code": unit.code,
        "name": unit.name,
        "kind": unit.kind,
        "description": unit.description,
        "sort_order": unit.sort_order,
        "is_active": unit.is_active,
        "source": unit.source,
    }


def topic_snapshot(topic: models.Topic) -> dict:
    return {
        "topic_id": topic.id,
        "code": topic.code,
        "name": topic.name,
        "description": topic.description,
        "sort_order": topic.sort_order,
        "is_active": topic.is_active,
    }


def calendar_snapshot(rule: models.CalendarRule | None, day: date) -> dict:
    return {
        "date": day.isoformat(),
        "is_workday": rule.is_workday if rule is not None else default_is_workday(day),
        "note": rule.note if rule is not None else None,
        "is_exception": rule is not None,
    }


def deadline_snapshot(setting: models.DeadlineSetting) -> dict:
    return {
        "version": setting.version,
        "workdays": setting.workdays,
        "effective_from": setting.effective_from.isoformat()
        if setting.effective_from
        else None,
        "note": setting.note,
    }


# ---------------------------------------------------------------- 单位


def get_unit(session: Session, unit_id: int) -> models.Unit:
    unit = session.get(models.Unit, unit_id)
    if unit is None:
        raise AppError(ErrorCode.NOT_FOUND, "单位不存在")
    return unit


def _lock_unit(session: Session, unit_id: int) -> models.Unit:
    """锁定当前行再比较版本，保证“检查版本→写入”之间不被并发改动穿插。"""

    unit = session.scalar(
        select(models.Unit)
        .where(models.Unit.id == unit_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if unit is None:
        raise AppError(ErrorCode.NOT_FOUND, "单位不存在")
    return unit


def _ensure_expected_version(
    row_version: int, expected_version: int, label: str
) -> None:
    if row_version != expected_version:
        raise AppError(
            ErrorCode.CONFLICT,
            "数据已被其他人修改，请刷新后重试",
            field_errors={"expected_version": f"{label}已被其他人修改，请刷新后重新编辑"},
        )


def _unit_conflict(session: Session, *, code: str | None, name: str, exclude_id: int | None) -> None:
    fields: dict[str, str] = {}
    if code is not None:
        query = select(models.Unit.id).where(func.lower(models.Unit.code) == code.lower())
        if exclude_id is not None:
            query = query.where(models.Unit.id != exclude_id)
        if session.scalar(query) is not None:
            fields["code"] = "单位编码已存在"
    query = select(models.Unit.id).where(models.Unit.name == name)
    if exclude_id is not None:
        query = query.where(models.Unit.id != exclude_id)
    if session.scalar(query) is not None:
        fields["name"] = "单位名称已存在"
    if fields:
        raise AppError(ErrorCode.CONFLICT, "单位编码或名称与现有目录重复", field_errors=fields)


def create_unit(session: Session, *, actor_id: int, payload: schemas.UnitCreateRequest) -> models.Unit:
    _unit_conflict(session, code=payload.code, name=payload.name, exclude_id=None)
    unit = models.Unit(
        code=payload.code.lower(),
        name=payload.name,
        kind=payload.kind,
        description=payload.description,
        sort_order=payload.sort_order,
        is_active=True,
        source="admin",
        row_version=1,
        created_by=actor_id,
        updated_by=actor_id,
    )
    session.add(unit)
    _flush_unit(session)
    write_audit(
        session,
        actor_id=actor_id,
        entity_type=ENTITY_UNIT,
        entity_id=unit.id,
        action=ACTION_CREATE,
        reason=payload.reason,
        before=None,
        after=unit_snapshot(unit),
    )
    session.refresh(unit)
    return unit


def _flush_unit(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(ErrorCode.CONFLICT, "单位编码或名称与现有目录重复") from exc


def update_unit(
    session: Session,
    *,
    actor_id: int,
    unit_id: int,
    payload: schemas.UnitUpdateRequest,
) -> models.Unit:
    unit = _lock_unit(session, unit_id)
    _ensure_expected_version(unit.row_version, payload.expected_version, "单位")
    before = unit_snapshot(unit)
    if payload.name is not None and payload.name != unit.name:
        _unit_conflict(session, code=None, name=payload.name, exclude_id=unit.id)
        unit.name = payload.name
    if payload.kind is not None:
        unit.kind = payload.kind
    if payload.description is not None:
        unit.description = payload.description
    if payload.sort_order is not None:
        unit.sort_order = payload.sort_order
    unit.updated_by = actor_id
    after = unit_snapshot(unit)
    if before == after:
        raise AppError(ErrorCode.CONFLICT, "提交内容与当前值相同，未产生变更")
    unit.row_version += 1
    _flush_unit(session)
    write_audit(
        session,
        actor_id=actor_id,
        entity_type=ENTITY_UNIT,
        entity_id=unit.id,
        action=ACTION_UPDATE,
        reason=payload.reason,
        before=before,
        after=after,
    )
    session.refresh(unit)
    return unit


def set_unit_active(
    session: Session,
    *,
    actor_id: int,
    unit_id: int,
    is_active: bool,
    reason: str,
) -> models.Unit:
    unit = _lock_unit(session, unit_id)
    if unit.is_active is is_active:
        raise AppError(
            ErrorCode.CONFLICT, "单位已是该状态" if is_active else "单位已是停用状态"
        )
    before = unit_snapshot(unit)
    unit.is_active = is_active
    unit.updated_by = actor_id
    unit.row_version += 1
    _flush_unit(session)
    write_audit(
        session,
        actor_id=actor_id,
        entity_type=ENTITY_UNIT,
        entity_id=unit.id,
        action=ACTION_ENABLE if is_active else ACTION_DISABLE,
        reason=reason,
        before=before,
        after=unit_snapshot(unit),
    )
    session.refresh(unit)
    return unit


def list_units(
    session: Session,
    *,
    params: PageParams,
    include_inactive: bool = False,
    kind: str | None = None,
    keyword: str | None = None,
) -> dict:
    query = select(models.Unit)
    if not include_inactive:
        query = query.where(models.Unit.is_active.is_(True))
    if kind is not None:
        query = query.where(models.Unit.kind == kind)
    if keyword:
        pattern = f"%{keyword.strip()}%"
        query = query.where(
            models.Unit.name.ilike(pattern) | models.Unit.code.ilike(pattern)
        )
    query = query.order_by(models.Unit.sort_order, models.Unit.id)
    rows = session.scalars(query.offset(params.offset).limit(params.limit)).all()
    total = session.scalar(_count_of(query)) or 0
    return build_page([schemas.UnitOut.model_validate(row) for row in rows], params, total)


def projection_unit(session: Session, unit_id: int) -> schemas.UnitProjectionOut:
    unit = get_unit(session, unit_id)
    return schemas.UnitProjectionOut(**unit_snapshot(unit))


def unit_view(unit: models.Unit) -> schemas.UnitOut:
    return schemas.UnitOut.model_validate(unit)


def topic_view(topic: models.Topic) -> schemas.TopicOut:
    return schemas.TopicOut.model_validate(topic)


# ---------------------------------------------------------------- 主题


def get_topic(session: Session, topic_id: int) -> models.Topic:
    topic = session.get(models.Topic, topic_id)
    if topic is None:
        raise AppError(ErrorCode.NOT_FOUND, "主题不存在")
    return topic


def _lock_topic(session: Session, topic_id: int) -> models.Topic:
    """锁定当前行再比较版本，保证“检查版本→写入”之间不被并发改动穿插。"""

    topic = session.scalar(
        select(models.Topic)
        .where(models.Topic.id == topic_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if topic is None:
        raise AppError(ErrorCode.NOT_FOUND, "主题不存在")
    return topic


def _topic_conflict(
    session: Session, *, code: str | None, name: str, exclude_id: int | None
) -> None:
    fields: dict[str, str] = {}
    if code is not None:
        query = select(models.Topic.id).where(func.lower(models.Topic.code) == code.lower())
        if exclude_id is not None:
            query = query.where(models.Topic.id != exclude_id)
        if session.scalar(query) is not None:
            fields["code"] = "主题编码已存在"
    query = select(models.Topic.id).where(models.Topic.name == name)
    if exclude_id is not None:
        query = query.where(models.Topic.id != exclude_id)
    if session.scalar(query) is not None:
        fields["name"] = "主题名称已存在"
    if fields:
        raise AppError(ErrorCode.CONFLICT, "主题编码或名称与现有目录重复", field_errors=fields)


def _flush_topic(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(ErrorCode.CONFLICT, "主题编码或名称与现有目录重复") from exc


def create_topic(
    session: Session, *, actor_id: int, payload: schemas.TopicCreateRequest
) -> models.Topic:
    _topic_conflict(session, code=payload.code, name=payload.name, exclude_id=None)
    topic = models.Topic(
        code=payload.code.lower(),
        name=payload.name,
        description=payload.description,
        sort_order=payload.sort_order,
        is_active=True,
        row_version=1,
        created_by=actor_id,
        updated_by=actor_id,
    )
    session.add(topic)
    _flush_topic(session)
    write_audit(
        session,
        actor_id=actor_id,
        entity_type=ENTITY_TOPIC,
        entity_id=topic.id,
        action=ACTION_CREATE,
        reason=payload.reason,
        before=None,
        after=topic_snapshot(topic),
    )
    session.refresh(topic)
    return topic


def update_topic(
    session: Session,
    *,
    actor_id: int,
    topic_id: int,
    payload: schemas.TopicUpdateRequest,
) -> models.Topic:
    topic = _lock_topic(session, topic_id)
    _ensure_expected_version(topic.row_version, payload.expected_version, "主题")
    before = topic_snapshot(topic)
    if payload.name is not None and payload.name != topic.name:
        _topic_conflict(session, code=None, name=payload.name, exclude_id=topic.id)
        topic.name = payload.name
    if payload.description is not None:
        topic.description = payload.description
    if payload.sort_order is not None:
        topic.sort_order = payload.sort_order
    topic.updated_by = actor_id
    after = topic_snapshot(topic)
    if before == after:
        raise AppError(ErrorCode.CONFLICT, "提交内容与当前值相同，未产生变更")
    topic.row_version += 1
    _flush_topic(session)
    write_audit(
        session,
        actor_id=actor_id,
        entity_type=ENTITY_TOPIC,
        entity_id=topic.id,
        action=ACTION_UPDATE,
        reason=payload.reason,
        before=before,
        after=after,
    )
    session.refresh(topic)
    return topic


def set_topic_active(
    session: Session,
    *,
    actor_id: int,
    topic_id: int,
    is_active: bool,
    reason: str,
) -> models.Topic:
    topic = _lock_topic(session, topic_id)
    if topic.is_active is is_active:
        raise AppError(ErrorCode.CONFLICT, "主题已是该状态")
    before = topic_snapshot(topic)
    topic.is_active = is_active
    topic.updated_by = actor_id
    topic.row_version += 1
    _flush_topic(session)
    write_audit(
        session,
        actor_id=actor_id,
        entity_type=ENTITY_TOPIC,
        entity_id=topic.id,
        action=ACTION_ENABLE if is_active else ACTION_DISABLE,
        reason=reason,
        before=before,
        after=topic_snapshot(topic),
    )
    session.refresh(topic)
    return topic


def list_topics(
    session: Session,
    *,
    params: PageParams,
    include_inactive: bool = False,
    keyword: str | None = None,
) -> dict:
    query = select(models.Topic)
    if not include_inactive:
        query = query.where(models.Topic.is_active.is_(True))
    if keyword:
        pattern = f"%{keyword.strip()}%"
        query = query.where(
            models.Topic.name.ilike(pattern) | models.Topic.code.ilike(pattern)
        )
    query = query.order_by(models.Topic.sort_order, models.Topic.id)
    rows = session.scalars(query.offset(params.offset).limit(params.limit)).all()
    total = session.scalar(_count_of(query)) or 0
    return build_page([schemas.TopicOut.model_validate(row) for row in rows], params, total)


def projection_topic(session: Session, topic_id: int) -> schemas.TopicProjectionOut:
    topic = get_topic(session, topic_id)
    return schemas.TopicProjectionOut(
        topic_id=topic.id, code=topic.code, name=topic.name, is_active=topic.is_active
    )


# ---------------------------------------------------------------- 主题与单位关联


def _find_topic_unit(session: Session, topic_id: int, unit_id: int) -> models.TopicUnit | None:
    return session.scalar(
        select(models.TopicUnit).where(
            models.TopicUnit.topic_id == topic_id, models.TopicUnit.unit_id == unit_id
        )
    )


def get_topic_unit_state(session: Session, topic_id: int, unit_id: int) -> schemas.TopicUnitProjectionOut:
    get_topic(session, topic_id)
    get_unit(session, unit_id)
    link = _find_topic_unit(session, topic_id, unit_id)
    return schemas.TopicUnitProjectionOut(
        topic_id=topic_id,
        unit_id=unit_id,
        associated=link is not None,
        is_active=bool(link is not None and link.is_active),
    )


def set_topic_unit(
    session: Session, *, actor_id: int, payload: schemas.TopicUnitSetRequest
) -> schemas.TopicUnitOut:
    topic = get_topic(session, payload.topic_id)
    unit = get_unit(session, payload.unit_id)
    link = _find_topic_unit(session, payload.topic_id, payload.unit_id)
    before = (
        None
        if link is None
        else {"topic_id": link.topic_id, "unit_id": link.unit_id, "is_active": link.is_active}
    )
    if link is None:
        link = models.TopicUnit(
            topic_id=payload.topic_id,
            unit_id=payload.unit_id,
            is_active=payload.is_active,
            created_by=actor_id,
            updated_by=actor_id,
        )
        session.add(link)
        _flush_topic_unit(session)
    else:
        if link.is_active is payload.is_active:
            raise AppError(ErrorCode.CONFLICT, "关联已是该状态")
        link.is_active = payload.is_active
        link.updated_by = actor_id
        _flush_topic_unit(session)
    write_audit(
        session,
        actor_id=actor_id,
        entity_type=ENTITY_TOPIC_UNIT,
        entity_id=link.id,
        action=ACTION_SET,
        reason=payload.reason,
        before=before,
        after={"topic_id": link.topic_id, "unit_id": link.unit_id, "is_active": link.is_active},
    )
    session.refresh(link)
    return schemas.TopicUnitOut(
        id=link.id,
        topic_id=link.topic_id,
        topic_name=topic.name,
        unit_id=link.unit_id,
        unit_name=unit.name,
        is_active=link.is_active,
    )


def _flush_topic_unit(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(ErrorCode.CONFLICT, "主题与单位的关联已存在") from exc


def list_topic_units(
    session: Session,
    *,
    params: PageParams,
    topic_id: int | None = None,
    unit_id: int | None = None,
    include_inactive: bool = False,
) -> dict:
    query = (
        select(models.TopicUnit, models.Topic.name, models.Unit.name)
        .join(models.Topic, models.Topic.id == models.TopicUnit.topic_id)
        .join(models.Unit, models.Unit.id == models.TopicUnit.unit_id)
    )
    if not include_inactive:
        query = query.where(models.TopicUnit.is_active.is_(True))
    if topic_id is not None:
        query = query.where(models.TopicUnit.topic_id == topic_id)
    if unit_id is not None:
        query = query.where(models.TopicUnit.unit_id == unit_id)
    query = query.order_by(models.TopicUnit.topic_id, models.TopicUnit.unit_id)
    rows = session.execute(query.offset(params.offset).limit(params.limit)).all()
    total = session.scalar(_count_of(query)) or 0
    items = [
        schemas.TopicUnitOut(
            id=link.id,
            topic_id=link.topic_id,
            topic_name=topic_name,
            unit_id=link.unit_id,
            unit_name=unit_name,
            is_active=link.is_active,
        )
        for link, topic_name, unit_name in rows
    ]
    return build_page(items, params, total)


# ---------------------------------------------------------------- 工作日历


def _check_window(start: date, end: date) -> None:
    if end < start:
        raise AppError(
            ErrorCode.VALIDATION_FAILED, "日期区间的结束日期不能早于开始日期", field_errors={"end": "不得早于开始日期"}
        )
    if (end - start).days + 1 > MAX_WINDOW_DAYS:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            f"一次最多查询 {MAX_WINDOW_DAYS} 天",
            field_errors={"end": f"区间不得超过 {MAX_WINDOW_DAYS} 天"},
        )


def calendar_window(session: Session, *, start: date, end: date) -> schemas.CalendarWindowOut:
    """返回区间内每一天的工作日判定：默认周末休息，例外按登记值覆盖。"""

    _check_window(start, end)
    rules = {
        rule.date: rule
        for rule in session.scalars(
            select(models.CalendarRule).where(
                models.CalendarRule.date >= start, models.CalendarRule.date <= end
            )
        ).all()
    }
    days: list[schemas.CalendarDayOut] = []
    current = start
    while current <= end:
        rule = rules.get(current)
        days.append(
            schemas.CalendarDayOut(
                date=current,
                is_workday=rule.is_workday if rule is not None else default_is_workday(current),
                note=rule.note if rule is not None else None,
            )
        )
        current += timedelta(days=1)
    return schemas.CalendarWindowOut(
        start=start,
        end=end,
        workday_count=sum(1 for day in days if day.is_workday),
        days=days,
    )


def set_calendar_day(
    session: Session,
    *,
    actor_id: int,
    day: date,
    payload: schemas.CalendarSetRequest,
) -> schemas.CalendarDayOut:
    rule = session.scalar(select(models.CalendarRule).where(models.CalendarRule.date == day))
    before = calendar_snapshot(rule, day)
    if rule is None:
        rule = models.CalendarRule(
            date=day,
            is_workday=payload.is_workday,
            note=payload.note,
            created_by=actor_id,
            updated_by=actor_id,
        )
        session.add(rule)
    else:
        if rule.is_workday is payload.is_workday and rule.note == payload.note:
            raise AppError(ErrorCode.CONFLICT, "该日期已是相同设置，未产生变更")
        rule.is_workday = payload.is_workday
        rule.note = payload.note
        rule.updated_by = actor_id
    session.flush()
    write_audit(
        session,
        actor_id=actor_id,
        entity_type=ENTITY_CALENDAR,
        entity_id=day.toordinal(),
        action=ACTION_SET,
        reason=payload.reason,
        before=before,
        after=calendar_snapshot(rule, day),
    )
    session.refresh(rule)
    return schemas.CalendarDayOut(date=day, is_workday=rule.is_workday, note=rule.note)


def reset_calendar_day(session: Session, *, actor_id: int, day: date, reason: str) -> None:
    rule = session.scalar(select(models.CalendarRule).where(models.CalendarRule.date == day))
    if rule is None:
        raise AppError(ErrorCode.NOT_FOUND, "该日期没有单独设置，按默认规则处理")
    before = calendar_snapshot(rule, day)
    session.delete(rule)
    session.flush()
    write_audit(
        session,
        actor_id=actor_id,
        entity_type=ENTITY_CALENDAR,
        entity_id=day.toordinal(),
        action=ACTION_RESET,
        reason=reason,
        before=before,
        after=calendar_snapshot(None, day),
    )
    session.flush()


# ---------------------------------------------------------------- 答复时限设置


def current_deadline(session: Session) -> models.DeadlineSetting:
    today = today_beijing()
    applicable = (
        select(models.DeadlineSetting)
        .where(
            (models.DeadlineSetting.effective_from.is_(None))
            | (models.DeadlineSetting.effective_from <= today)
        )
        .order_by(models.DeadlineSetting.version.desc())
    )
    setting = session.scalars(applicable.limit(1)).first()
    if setting is not None:
        return setting
    fallback = session.scalars(
        select(models.DeadlineSetting).order_by(models.DeadlineSetting.version.asc()).limit(1)
    ).first()
    if fallback is None:
        raise AppError(ErrorCode.INTERNAL_ERROR, "缺少答复时限设置，请先执行目录种子")
    return fallback


def deadline_settings(session: Session) -> schemas.DeadlineSettingsOut:
    current = current_deadline(session)
    history = session.scalars(
        select(models.DeadlineSetting).order_by(models.DeadlineSetting.version.desc())
    ).all()
    return schemas.DeadlineSettingsOut(
        current=schemas.DeadlineSettingOut.model_validate(current),
        history=[schemas.DeadlineSettingOut.model_validate(row) for row in history],
    )


def update_deadline(
    session: Session, *, actor_id: int, payload: schemas.DeadlineUpdateRequest
) -> schemas.DeadlineSettingOut:
    current = current_deadline(session)
    latest_version = session.scalar(select(func.max(models.DeadlineSetting.version))) or 0
    same_as_current = (
        current.workdays == payload.workdays
        and payload.effective_from is None
        and (payload.note is None or payload.note == current.note)
    )
    if same_as_current:
        raise AppError(ErrorCode.CONFLICT, "答复时限已是相同设置，未产生新版本")
    setting = models.DeadlineSetting(
        version=latest_version + 1,
        workdays=payload.workdays,
        effective_from=payload.effective_from,
        note=payload.note,
        created_by=actor_id,
        updated_by=actor_id,
    )
    session.add(setting)
    session.flush()
    write_audit(
        session,
        actor_id=actor_id,
        entity_type=ENTITY_DEADLINE,
        entity_id=setting.id,
        action=ACTION_SET,
        reason=payload.reason,
        before=deadline_snapshot(current),
        after=deadline_snapshot(setting),
    )
    session.refresh(setting)
    return schemas.DeadlineSettingOut.model_validate(setting)
