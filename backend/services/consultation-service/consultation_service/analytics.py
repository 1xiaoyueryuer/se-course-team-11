"""按咨询分页。每类评价最多一条，先对阶段进展取最早时间，避免多次进展放大计数。"""

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session, aliased

from consultation_service.models import Consultation, Evaluation, Supervision, TimelineEvent
from se_course_common.pagination import PageParams, build_page


def analytics_projection(session: Session, params: PageParams) -> dict:
    total = session.scalar(select(func.count()).select_from(Consultation))
    batch = (
        select(
            Consultation.id,
            Consultation.status,
            Consultation.unit_id,
            Consultation.unit_name,
            Consultation.topic_id,
            Consultation.topic_name,
            Consultation.created_at,
            Consultation.closed_at,
            Consultation.first_reply_at,
            Consultation.stage_started_at,
            Consultation.stage_due_at,
        )
        .order_by(Consultation.id)
        .offset(params.offset)
        .limit(params.limit)
        .cte("batch")
    )
    progress = (
        select(TimelineEvent.consultation_id, func.min(TimelineEvent.created_at).label("at"))
        .join(batch, batch.c.id == TimelineEvent.consultation_id)
        .where(TimelineEvent.event_type == "progress")
        .group_by(TimelineEvent.consultation_id)
        .subquery()
    )
    initial = aliased(Evaluation)
    follow_up = aliased(Evaluation)
    first_reply = func.least(batch.c.first_reply_at, progress.c.at)
    # 判断“阶段是否在首次回复之后重启”时必须用同一时钟：
    # first_reply_at 与 stage_started_at 都由服务端 Python 写入，而 progress.created_at
    # 由数据库 now() 生成，两者可能有微小偏差；直接用 least() 比较会把正常按时回复误判为缺失时限。
    first_reply_same_clock = func.coalesce(batch.c.first_reply_at, progress.c.at)
    # 改派或整改可能已覆盖首次回复所在阶段的截止日。
    first_due = case(
        (batch.c.stage_started_at > first_reply_same_clock, None),
        else_=batch.c.stage_due_at,
    )
    query = (
        select(
            batch.c.id,
            batch.c.status,
            batch.c.unit_id,
            batch.c.unit_name,
            batch.c.topic_id,
            batch.c.topic_name,
            batch.c.created_at,
            batch.c.closed_at,
            first_reply.label("first_reply_at"),
            first_due.label("first_reply_due"),
            initial.rating.label("initial_rating"),
            initial.created_at.label("initial_at"),
            follow_up.rating.label("follow_up_rating"),
            follow_up.created_at.label("follow_up_at"),
        )
        .outerjoin(progress, progress.c.consultation_id == batch.c.id)
        .outerjoin(initial, and_(initial.consultation_id == batch.c.id, initial.kind == "initial"))
        .outerjoin(
            follow_up,
            and_(follow_up.consultation_id == batch.c.id, follow_up.kind == "follow_up"),
        )
        .order_by(batch.c.id)
    )
    return build_page([dict(row) for row in session.execute(query).mappings()], params, total)


def supervision_analytics_projection(session: Session, params: PageParams) -> dict:
    """按督办记录分页输出历史事实；只带单位、主题快照，不含学生身份与正文。"""

    total = session.scalar(select(func.count()).select_from(Supervision)) or 0
    query = (
        select(
            Supervision.id,
            Supervision.consultation_id,
            Consultation.unit_id,
            Consultation.unit_name,
            Consultation.topic_id,
            Consultation.topic_name,
            Supervision.trigger_type,
            Supervision.rule_version,
            Supervision.stage_no,
            Supervision.due_at,
            Supervision.status,
            Supervision.created_at,
            Supervision.resolved_at,
        )
        .join(Consultation, Consultation.id == Supervision.consultation_id)
        .order_by(Supervision.id)
        .offset(params.offset)
        .limit(params.limit)
    )
    return build_page([dict(row) for row in session.execute(query).mappings()], params, total)
