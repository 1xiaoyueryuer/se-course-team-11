"""图片落盘：本地受控目录 + 不可猜对象键。

库里只存元数据与对象键；读取时先按对象键做格式校验，避免路径穿越。
真实对象存储（S3 等）在需要时替换本模块，接口保持不变。
"""

from pathlib import Path
from uuid import uuid4

from consultation_service.config import get_settings

ALLOWED_MIME = {"image/jpeg": "jpg", "image/png": "png"}
KEY_PATTERN = r"^[0-9a-f]{32}\.(jpg|png)$"


def image_root() -> Path:
    root = Path(get_settings().upload_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def new_key(mime: str) -> str:
    return f"{uuid4().hex}.{ALLOWED_MIME[mime]}"


def is_valid_key(key: str) -> bool:
    import re

    return bool(re.fullmatch(KEY_PATTERN, key))


def save_image(key: str, content: bytes) -> None:
    (image_root() / key).write_bytes(content)


def image_path(key: str) -> Path | None:
    """按对象键定位文件；键不合法或文件缺失返回 ``None``（不抛异常、不泄露路径）。"""

    if not is_valid_key(key):
        return None
    path = image_root() / key
    return path if path.is_file() else None


def read_image(key: str) -> bytes | None:
    path = image_path(key)
    return path.read_bytes() if path else None
