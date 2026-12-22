from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import false, func, or_, select
from sqlalchemy.orm import Session

from consultation_service.config import get_settings
from consultation_service.models import Ticket, TicketEvent, TicketImage
from consultation_service.principal import Principal
from consultation_service.schemas import (
    ActionType,
    StaffTicketItemOut,
    StaffTicketListOut,
    StudentBriefOut,
    TicketCoreOut,
    TicketDetailOut,
    TicketEventOut,
    TicketEventResultOut,
    TicketImageOut,
    TicketListItemOut,
    TicketListOut,
    TicketMineItemOut,
    TicketMineListOut,
    TicketStaffDetailOut,
    TicketStatusOut,
    TicketUnitOut,
)
from consultation_service import image_storage
from se_course_common.errors import AppError, ErrorCode
from se_course_common.identity_client import IdentityDirectory, UnitRef, UserRef

ALLOWED_ACTIONS: dict[str, list[str]] = {
    "submitted": ["accept", "reply", "close"],
    "processing": ["reply", "close"],
    "replied": ["reply", "close"],
    "closed": [],
}

TRANSITIONS: dict[str, dict[str, str]] = {
    "submitted": {"accept": "processing", "reply": "replied", "close": "closed"},
    "processing": {"reply": "replied", "close": "closed"},
    "replied": {"reply": "replied", "close": "closed"},
    "closed": {},
}


def allowed_actions(status: str) -> list[str]:
    return list(ALLOWED_ACTIONS.get(status, []))


def content_excerpt(content: str) -> str:
    return content[:120]


def _visibility_condition(current_user: Principal):
    if current_user.role == "student":
        return or_(Ticket.is_public.is_(True), Ticket.student_id == current_user.id)
    if current_user.role == "staff":
        return Ticket.unit_id == current_user.unit_id
    return false()


def _visible_ticket(db: Session, current_user: Principal, ticket_id: int) -> Ticket | None:
    return db.scalar(
        select(Ticket).where(Ticket.id == ticket_id, _visibility_condition(current_user))
    )


def _visible_ticket_or_404(db: Session, current_user: Principal, ticket_id: int) -> Ticket:
    ticket = _visible_ticket(db, current_user, ticket_id)
    if ticket is None:
        raise AppError(ErrorCode.TICKET_NOT_FOUND, "问题不存在或无权访问")
    return ticket


def _staff_ticket_or_404(db: Session, current_user: Principal, ticket_id: int) -> Ticket:
    ticket = db.scalar(
        select(Ticket).where(Ticket.id == ticket_id, Ticket.unit_id == current_user.unit_id)
    )
    if ticket is None:
        raise AppError(ErrorCode.TICKET_NOT_FOUND, "问题不存在或无权访问")
    return ticket


def _require_unit(directory: IdentityDirectory, unit_id: int) -> UnitRef:
    unit = directory.unit(unit_id)
    if unit is None:
        raise AppError(ErrorCode.INTERNAL_ERROR, "工单关联的单位不存在")
    return unit


def _require_user(directory: IdentityDirectory, user_id: int) -> UserRef:
    user = directory.user(user_id)
    if user is None:
        raise AppError(ErrorCode.INTERNAL_ERROR, "工单关联的账号不存在")
    return user


def _unit_out(unit: UnitRef) -> TicketUnitOut:
    return TicketUnitOut(id=unit.id, name=unit.name)


def _student_out(user: UserRef) -> StudentBriefOut:
    return StudentBriefOut(student_no=user.username, display_name=user.display_name)


def _event_out(event: TicketEvent, unit: UnitRef) -> TicketEventOut:
    return TicketEventOut(
        id=event.id,
        event_type=event.event_type,
        status_after=event.status_after,
        content=event.content,
        actor_unit=_unit_out(unit),
        created_at=event.created_at,
    )


def _image_out(image: TicketImage) -> TicketImageOut:
    return TicketImageOut(
        id=image.id,
        original_name=image.original_name,
        mime=image.mime,
        byte_size=image.byte_size,
        created_at=image.created_at,
    )


def _detail_out(
    directory: IdentityDirectory, ticket: Ticket, current_user: Principal
) -> TicketDetailOut:
    can_see_identity = current_user.role == "staff" or ticket.student_id == current_user.id
    unit = _require_unit(directory, ticket.unit_id)
    student = _student_out(_require_user(directory, ticket.student_id)) if can_see_identity else None
    actor_units = directory.units({event.actor_unit_id for event in ticket.events})
    core = TicketCoreOut(
        id=ticket.id,
        public_no=ticket.public_no,
        unit=_unit_out(unit),
        content=ticket.content,
        contact_phone=ticket.contact_phone if can_see_identity else None,
        status=ticket.status,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )
    events = []
    for event in ticket.events:
        actor_unit = actor_units.get(event.actor_unit_id)
        if actor_unit is None:
            raise AppError(ErrorCode.INTERNAL_ERROR, "工单处理记录关联的单位不存在")
        events.append(_event_out(event, actor_unit))
    return TicketDetailOut(
        ticket=core,
        student=student,
        images=[_image_out(image) for image in ticket.images],
        events=events,
    )


def _last_event_map(db: Session, tickets: list[Ticket]) -> dict[int, datetime]:
    if not tickets:
        return {}
    rows = db.execute(
        select(TicketEvent.ticket_id, func.max(TicketEvent.created_at))
        .where(TicketEvent.ticket_id.in_([ticket.id for ticket in tickets]))
        .group_by(TicketEvent.ticket_id)
    ).all()
    return {ticket_id: last_event_at for ticket_id, last_event_at in rows}


def create_ticket(
    db: Session,
    directory: IdentityDirectory,
    current_user: Principal,
    *,
    unit_id: int,
    content: str,
    contact_phone: str | None,
    uploads: list | None,
) -> TicketDetailOut:
    settings = get_settings()
    content = (content or "").strip()
    if len(content) < 10 or len(content) > 2000:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "问题正文需为 10～2000 个字符",
            {"content": "问题正文需为 10～2000 个字符"},
        )

    resolved_phone = (contact_phone or "").strip() or (current_user.phone or "")
    if not resolved_phone or len(resolved_phone) > 20:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "预留电话不能为空且不能超过 20 个字符",
            {"contact_phone": "预留电话不能为空且不能超过 20 个字符"},
        )

    unit = directory.unit(unit_id)
    if unit is None or not unit.is_active:
        raise AppError(ErrorCode.UNIT_NOT_FOUND, "单位不存在或已停用")

    upload_list = uploads or []
    if len(upload_list) > settings.max_images_per_ticket:
        raise AppError(
            ErrorCode.IMAGE_COUNT_EXCEEDED,
            f"最多上传 {settings.max_images_per_ticket} 张图片",
        )

    prepared = [image_storage.prepare_image(upload) for upload in upload_list]
    saved_paths: list[str] = []
    try:
        for image in prepared:
            image_storage.save_image(image)
            saved_paths.append(image.relative_path)

        now = datetime.now(timezone.utc)
        ticket = Ticket(
            student_id=current_user.id,
            unit_id=unit.id,
            content=content,
            contact_phone=resolved_phone,
            is_public=True,
            status="submitted",
            created_at=now,
            updated_at=now,
        )
        db.add(ticket)
        db.flush()
        db.add(
            TicketEvent(
                ticket_id=ticket.id,
                event_type="submit",
                status_after="submitted",
                content=None,
                actor_user_id=current_user.id,
                actor_unit_id=unit.id,
                created_at=now,
            )
        )
        for image in prepared:
            db.add(
                TicketImage(
                    ticket_id=ticket.id,
                    storage_path=image.relative_path,
                    original_name=image.original_name,
                    mime=image.mime,
                    byte_size=image.byte_size,
                    sha256=image.sha256,
                    created_at=now,
                )
            )
        db.commit()
    except Exception:
        db.rollback()
        image_storage.delete_images(saved_paths)
        raise

    created = db.scalar(select(Ticket).where(Ticket.id == ticket.id))
    if created is None:
        raise AppError(ErrorCode.INTERNAL_ERROR, "问题创建后无法读取")
    return _detail_out(directory, created, current_user)


def list_public_tickets(
    db: Session,
    directory: IdentityDirectory,
    current_user: Principal,
    *,
    unit_id: int | None,
    status: str | None,
    keyword: str | None,
    page: int,
    page_size: int,
    sort: str,
) -> TicketListOut:
    conditions = [_visibility_condition(current_user)]
    if unit_id is not None:
        conditions.append(Ticket.unit_id == unit_id)
    if status is not None:
        conditions.append(Ticket.status == status)
    cleaned_keyword = (keyword or "").strip()
    if cleaned_keyword:
        conditions.append(Ticket.content.ilike(f"%{cleaned_keyword}%"))

    stmt = select(Ticket).where(*conditions)
    if sort == "oldest":
        stmt = stmt.order_by(Ticket.created_at.asc(), Ticket.id.asc())
    else:
        stmt = stmt.order_by(Ticket.created_at.desc(), Ticket.id.desc())

    total = db.scalar(select(func.count(Ticket.id)).where(*conditions)) or 0
    tickets = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    units = directory.units({ticket.unit_id for ticket in tickets})
    items = []
    for ticket in tickets:
        unit = units.get(ticket.unit_id)
        if unit is None:
            raise AppError(ErrorCode.INTERNAL_ERROR, "工单关联的单位不存在")
        items.append(
            TicketListItemOut(
                id=ticket.id,
                public_no=ticket.public_no,
                unit=_unit_out(unit),
                content_excerpt=content_excerpt(ticket.content),
                status=ticket.status,
                image_count=len(ticket.images),
                created_at=ticket.created_at,
                updated_at=ticket.updated_at,
            )
        )
    return TicketListOut(items=items, total=total, page=page, page_size=page_size)


def list_my_tickets(
    db: Session,
    directory: IdentityDirectory,
    current_user: Principal,
    *,
    status: str | None,
    page: int,
    page_size: int,
) -> TicketMineListOut:
    conditions = [Ticket.student_id == current_user.id]
    if status is not None:
        conditions.append(Ticket.status == status)
    stmt = (
        select(Ticket).where(*conditions).order_by(Ticket.created_at.desc(), Ticket.id.desc())
    )
    total = db.scalar(select(func.count(Ticket.id)).where(*conditions)) or 0
    tickets = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    last_events = _last_event_map(db, tickets)
    units = directory.units({ticket.unit_id for ticket in tickets})
    items = []
    for ticket in tickets:
        unit = units.get(ticket.unit_id)
        if unit is None:
            raise AppError(ErrorCode.INTERNAL_ERROR, "工单关联的单位不存在")
        items.append(
            TicketMineItemOut(
                id=ticket.id,
                public_no=ticket.public_no,
                unit=_unit_out(unit),
                content_excerpt=content_excerpt(ticket.content),
                status=ticket.status,
                last_event_at=last_events[ticket.id],
                created_at=ticket.created_at,
            )
        )
    return TicketMineListOut(items=items, total=total, page=page, page_size=page_size)


def get_ticket_detail(
    db: Session, directory: IdentityDirectory, current_user: Principal, ticket_id: int
) -> TicketDetailOut:
    return _detail_out(directory, _visible_ticket_or_404(db, current_user, ticket_id), current_user)


def get_ticket_image(
    db: Session, current_user: Principal, ticket_id: int, image_id: int
) -> tuple[TicketImage, Path]:
    ticket = _visible_ticket_or_404(db, current_user, ticket_id)
    image = db.scalar(
        select(TicketImage).where(
            TicketImage.id == image_id,
            TicketImage.ticket_id == ticket.id,
        )
    )
    if image is None:
        raise AppError(ErrorCode.TICKET_NOT_FOUND, "图片不存在或无权访问")
    path = image_storage.resolve_stored_image(image.storage_path)
    if not path.is_file():
        raise AppError(ErrorCode.TICKET_NOT_FOUND, "图片不存在或无权访问")
    return image, path


def list_staff_tickets(
    db: Session,
    directory: IdentityDirectory,
    current_user: Principal,
    *,
    unit_id: int | None,
    status: str | None,
    keyword: str | None,
    page: int,
    page_size: int,
    sort: str,
) -> StaffTicketListOut:
    if unit_id is not None and unit_id != current_user.unit_id:
        raise AppError(ErrorCode.FORBIDDEN_ROLE, "只能查看本单位问题")
    conditions = [Ticket.unit_id == current_user.unit_id]
    if status is not None:
        conditions.append(Ticket.status == status)
    cleaned_keyword = (keyword or "").strip()
    if cleaned_keyword:
        conditions.append(Ticket.content.ilike(f"%{cleaned_keyword}%"))

    stmt = select(Ticket).where(*conditions)
    if sort == "oldest":
        stmt = stmt.order_by(Ticket.created_at.asc(), Ticket.id.asc())
    else:
        stmt = stmt.order_by(Ticket.created_at.desc(), Ticket.id.desc())

    total = db.scalar(select(func.count(Ticket.id)).where(*conditions)) or 0
    tickets = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    last_events = _last_event_map(db, tickets)
    students = directory.users({ticket.student_id for ticket in tickets})
    items = []
    for ticket in tickets:
        student = students.get(ticket.student_id)
        if student is None:
            raise AppError(ErrorCode.INTERNAL_ERROR, "工单关联的账号不存在")
        items.append(
            StaffTicketItemOut(
                id=ticket.id,
                public_no=ticket.public_no,
                student=_student_out(student),
                contact_phone=ticket.contact_phone,
                content_excerpt=content_excerpt(ticket.content),
                status=ticket.status,
                last_event_at=last_events[ticket.id],
                created_at=ticket.created_at,
            )
        )
    return StaffTicketListOut(items=items, total=total, page=page, page_size=page_size)


def get_staff_ticket_detail(
    db: Session, directory: IdentityDirectory, current_user: Principal, ticket_id: int
) -> TicketStaffDetailOut:
    ticket = _staff_ticket_or_404(db, current_user, ticket_id)
    detail = _detail_out(directory, ticket, current_user)
    return TicketStaffDetailOut(
        **detail.model_dump(),
        allowed_actions=allowed_actions(ticket.status),
    )


def _normalize_event_content(
    event_type: ActionType,
    current_status: str,
    content: str | None,
) -> str | None:
    if event_type == "accept":
        return None

    normalized = content.strip() if content is not None else None
    if event_type == "reply":
        if not normalized:
            raise AppError(
                ErrorCode.VALIDATION_FAILED,
                "回复内容不能为空",
                {"content": "回复内容不能为空"},
            )
        if len(normalized) > 2000:
            raise AppError(
                ErrorCode.VALIDATION_FAILED,
                "回复内容不能超过 2000 个字符",
                {"content": "回复内容不能超过 2000 个字符"},
            )
        return normalized

    # close
    if normalized == "":
        normalized = None
    if current_status in {"submitted", "processing"} and not normalized:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "未回复直接关闭需要填写关闭说明",
            {"content": "未回复直接关闭需要填写关闭说明"},
        )
    if normalized is not None and len(normalized) > 2000:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "关闭说明不能超过 2000 个字符",
            {"content": "关闭说明不能超过 2000 个字符"},
        )
    return normalized


def apply_staff_event(
    db: Session,
    directory: IdentityDirectory,
    current_user: Principal,
    ticket_id: int,
    event_type: ActionType,
    content: str | None,
) -> TicketEventResultOut:
    ticket = db.scalar(
        select(Ticket)
        .where(Ticket.id == ticket_id, Ticket.unit_id == current_user.unit_id)
        .with_for_update(of=Ticket)
    )
    if ticket is None:
        raise AppError(ErrorCode.TICKET_NOT_FOUND, "问题不存在或无权访问")

    actions = allowed_actions(ticket.status)
    if event_type not in actions or event_type not in TRANSITIONS.get(ticket.status, {}):
        raise AppError(
            ErrorCode.TICKET_STATUS_CONFLICT,
            "当前状态不允许该操作",
            {"allowed_actions": actions},
        )

    normalized_content = _normalize_event_content(event_type, ticket.status, content)
    status_after = TRANSITIONS[ticket.status][event_type]
    now = datetime.now(timezone.utc)
    event = TicketEvent(
        ticket_id=ticket.id,
        event_type=event_type,
        status_after=status_after,
        content=normalized_content,
        actor_user_id=current_user.id,
        actor_unit_id=current_user.unit_id,
        created_at=now,
    )
    db.add(event)
    ticket.status = status_after
    ticket.updated_at = now
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(event)
    actor_unit = directory.unit(event.actor_unit_id)
    if actor_unit is None:
        raise AppError(ErrorCode.INTERNAL_ERROR, "工单处理记录关联的单位不存在")
    return TicketEventResultOut(
        ticket=TicketStatusOut(id=ticket.id, status=ticket.status, updated_at=ticket.updated_at),
        event=_event_out(event, actor_unit),
        allowed_actions=allowed_actions(ticket.status),
    )
