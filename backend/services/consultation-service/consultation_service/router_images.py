"""图片上传与读取。

上传走 ``multipart/form-data``（jpg／png，单张上限由配置控制）；库内只存不可猜的对象键。
读取按授权：已办结且公开的咨询图片对任何已登录用户可见（公开版本），其余情况只有本人、
目标单位经办人与学校管理员可读，无权限统一 404。
"""

import hashlib
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from consultation_service import service, storage
from consultation_service.db import SCHEMA
from consultation_service.deps import AdminActorDep, CurrentUserDep, PageQuery, SessionDep
from se_course_common.errors import AppError, ErrorCode
from se_course_common.idempotency import idempotency_key_dependency, run_idempotent_write

router = APIRouter(prefix="/api/v1", tags=["consultation-images"])

IdempotencyKey = Annotated[str | None, Depends(idempotency_key_dependency)]


@router.post("/images", status_code=201, summary="上传图片")
def upload_image(
    file: Annotated[UploadFile, File(description="jpg 或 png 图片")],
    session: SessionDep,
    actor: CurrentUserDep,
) -> dict:
    content = file.file.read()
    attachment = service.store_upload(
        session=session,
        uploader_id=actor.id,
        filename=file.filename,
        content_type=file.content_type or "",
        content=content,
    )
    return {
        "image_id": attachment.id,
        "url": f"/api/v1/images/{attachment.storage_key}",
        "mime": attachment.mime,
        "size_bytes": attachment.size_bytes,
    }


@router.get("/images/{key}", summary="读取图片")
def read_image(key: str, session: SessionDep, actor: CurrentUserDep) -> FileResponse:
    attachment, _, serve_key, media_type = service.image_for_reader(
        session, key=key, actor=actor
    )
    path = storage.image_path(serve_key)
    if path is None:
        raise AppError(ErrorCode.NOT_FOUND, "图片不存在")
    return FileResponse(
        path,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get("/admin/consultations/images", summary="管理员图片打码列表")
def admin_consultation_images(
    session: SessionDep, actor: AdminActorDep, params: PageQuery
) -> dict:
    return service.list_admin_consultation_images(session, actor=actor, params=params)


@router.post(
    "/admin/consultations/{consultation_id}/images/{image_id}/redact",
    summary="管理员确认图片打码并保存公开遮挡副本",
)
def redact_consultation_image(
    consultation_id: int,
    image_id: int,
    file: Annotated[UploadFile, File(description="遮挡后的公开副本（jpg 或 png）")],
    reason: Annotated[str, Form(min_length=1, max_length=200, description="操作原因")],
    session: SessionDep,
    actor: AdminActorDep,
    key: IdempotencyKey,
) -> JSONResponse:
    content = file.file.read()
    content_type = file.content_type or ""
    payload = {
        "consultation_id": consultation_id,
        "image_id": image_id,
        "reason": reason.strip(),
        "content_type": content_type,
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    status_code, body = run_idempotent_write(
        session=session,
        schema=SCHEMA,
        scope="consultation.image_redact",
        user_id=actor.id,
        key=key,
        payload=payload,
        action=lambda: service.redact_image(
            session,
            actor=actor,
            consultation_id=consultation_id,
            image_id=image_id,
            filename=file.filename,
            content_type=content_type,
            content=content,
            reason=reason,
        ),
        status_code=200,
    )
    return JSONResponse(status_code=status_code, content=body)
