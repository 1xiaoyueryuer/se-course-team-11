"""共享横切契约与工具。

本包只包含与业务实体无关的公共能力：错误信封、`request_id`、日志脱敏、认证与角色、
内部令牌与内部调用、分页、幂等键、数据库会话、健康检查与迁移辅助。
各服务只能在自己的 schema 内存放业务实体，禁止把业务模型放进本包。
"""

from se_course_common.errors import AppError, ErrorCode, error_body
from se_course_common.request_context import get_request_id, new_request_id, set_request_id

__all__ = [
    "AppError",
    "ErrorCode",
    "error_body",
    "get_request_id",
    "new_request_id",
    "set_request_id",
]
