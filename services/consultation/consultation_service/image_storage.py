import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from fastapi import UploadFile

from consultation_service.config import get_settings
from se_course_common.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
}


@dataclass(frozen=True)
class PreparedImage:
    relative_path: str
    original_name: str
    mime: str
    byte_size: int
    sha256: str
    content: bytes


def upload_root() -> Path:
    return Path(get_settings().upload_dir).resolve()


def _normalized_mime(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


def _safe_original_name(filename: str | None) -> str:
    name = (filename or "image").replace("\\", "/").split("/")[-1].strip()
    name = "".join(character for character in name if character.isprintable())
    if not name:
        return "image"
    return name[:255]


def prepare_image(upload: UploadFile) -> PreparedImage:
    settings = get_settings()
    mime = _normalized_mime(upload.content_type)
    if mime not in ALLOWED_IMAGE_TYPES:
        raise AppError(ErrorCode.IMAGE_TYPE_UNSUPPORTED, "只支持 jpg、png、webp、gif 格式的图片")

    max_bytes = settings.max_image_mb * 1024 * 1024
    data = upload.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise AppError(
            ErrorCode.IMAGE_TOO_LARGE,
            f"单张图片不能超过 {settings.max_image_mb} MB",
        )

    now = datetime.now(timezone.utc)
    relative_path = f"tickets/{now:%Y}/{now:%m}/{uuid.uuid4()}.{ALLOWED_IMAGE_TYPES[mime]}"
    return PreparedImage(
        relative_path=relative_path,
        original_name=_safe_original_name(upload.filename),
        mime=mime,
        byte_size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        content=data,
    )


def save_image(image: PreparedImage) -> Path:
    path = upload_root() / image.relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(image.content)
    return path


def delete_images(relative_paths: list[str]) -> None:
    root = upload_root()
    for relative_path in relative_paths:
        try:
            (root / relative_path).unlink(missing_ok=True)
        except OSError:
            logger.warning("Failed to clean up uploaded image %s", relative_path, exc_info=True)


def resolve_stored_image(storage_path: str) -> Path:
    root = upload_root()
    path = (root / storage_path).resolve()
    if not path.is_relative_to(root):
        raise AppError(ErrorCode.TICKET_NOT_FOUND, "图片不存在或无权访问")
    return path
