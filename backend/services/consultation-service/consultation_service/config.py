"""咨询办理服务设置。"""

from functools import lru_cache

from pydantic import Field

from se_course_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = Field(
        validation_alias="CONSULTATION_DATABASE_URL",
        description="本服务专用数据库账号连接串（只能访问 consultation schema）",
    )
    identity_base_url: str = Field(
        default="http://127.0.0.1:8001", validation_alias="IDENTITY_BASE_URL"
    )
    directory_base_url: str = Field(
        default="http://127.0.0.1:8002", validation_alias="DIRECTORY_BASE_URL"
    )
    upload_dir: str = Field(
        default="var/consultation-uploads",
        validation_alias="CONSULTATION_UPLOAD_DIR",
        description="图片落盘根目录；库内只存不可猜的对象键",
    )
    max_image_bytes: int = Field(
        default=1024 * 1024,
        validation_alias="CONSULTATION_MAX_IMAGE_BYTES",
        description="单张图片服务端上限 1MB；学生端上传前自动压缩，服务端拒绝超限原图",
    )
    max_images_per_consultation: int = Field(
        default=3, validation_alias="CONSULTATION_MAX_IMAGES"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
