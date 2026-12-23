"""图片上传与读取。

上传走 ``multipart/form-data``（jpg／png，单张上限由配置控制）；库内只存不可猜的对象键。
读取按授权：已办结且公开的咨询图片对任何已登录用户可见（公开版本），其余情况只有本人、
目标单位经办人与学校管理员可读，无权限统一 404。
"""

from typing import Annotated

from fastapi import APIRouter, File, UploadFile
from fastapi.responses import FileResponse

from consultation_service import service, storage
from consultation_service.deps import CurrentUserDep, SessionDep
from se_course_common.errors import AppError, ErrorCode

router = APIRouter(prefix="/api/v1", tags=["consultation-images"])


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
    attachment, _ = service.image_for_reader(session, key=key, actor=actor)
    path = storage.image_path(attachment.storage_key)
    if path is None:
        raise AppError(ErrorCode.NOT_FOUND, "图片不存在")
    return FileResponse(
        path,
        media_type=attachment.mime,
        headers={"Cache-Control": "private, max-age=3600"},
    )
