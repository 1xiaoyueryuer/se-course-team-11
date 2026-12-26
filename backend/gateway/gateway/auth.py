"""网关粗粒度鉴权：校验访问令牌并对明确的管理／经办前缀做角色约束。

对象级归属、账号启停用与令牌版本校验仍由各业务服务负责；网关只拦截缺失、无效或
角色明显不符的请求，不查询数据库，也不替代下游授权。
"""

from se_course_common.errors import AppError, ErrorCode
from se_course_common.security import CurrentUser, bearer_token, decode_access_token

# 身份服务命名空间：登录／刷新／注销／授权码兑换为公开端点，其余 /auth/* 由 identity
# 自行区分并校验访问令牌；网关透传身份命名空间，避免重复实现认证／资料端点的公开与
# 受保护划分（管理账号路径 /api/v1/admin/users 不在此列，仍受管理员角色前缀约束）。
AUTH_NAMESPACES = ("/api/v1/auth", "/api/v1/users", "/api/v1/profile")

# 无需登录即可读取的公开只读资源；带子操作的常见问题标记申请不在此列。
PUBLIC_GET_PATHS = frozenset({"/api/v1/faq"})
PUBLIC_GET_PREFIXES = ("/api/v1/public/consultations",)

# 前缀 -> 允许的角色。前缀按路径段匹配，避免 /unit 误伤 /units。
ROLE_PREFIXES: tuple[tuple[str, frozenset[str]], ...] = (
    ("/api/v1/admin", frozenset({"admin"})),
    ("/api/v1/unit", frozenset({"staff"})),
    ("/api/v1/analytics", frozenset({"admin"})),
    ("/api/v1/statistics", frozenset({"admin"})),
)


def _under_prefix(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def is_public_request(method: str, path: str) -> bool:
    """CORS 预检、身份认证命名空间与显式公开只读接口不要求网关令牌。"""

    upper = method.upper()
    if upper == "OPTIONS":
        return True
    if any(_under_prefix(path, namespace) for namespace in AUTH_NAMESPACES):
        return True
    if upper in {"GET", "HEAD"}:
        if path in PUBLIC_GET_PATHS:
            return True
        if any(_under_prefix(path, prefix) for prefix in PUBLIC_GET_PREFIXES):
            return True
    return False


def required_roles(path: str) -> frozenset[str] | None:
    """返回路径的粗粒度角色要求；没有固定角色要求的已登录接口返回 None。"""

    for prefix, roles in ROLE_PREFIXES:
        if _under_prefix(path, prefix):
            return roles
    return None


def authorize_request(
    *,
    method: str,
    path: str,
    authorization: str | None,
    secret: str,
) -> CurrentUser | None:
    """校验访问令牌与粗粒度角色；公开请求返回 None，失败抛出统一 AppError。"""

    if is_public_request(method, path):
        return None
    user = decode_access_token(bearer_token(authorization), secret=secret)
    roles = required_roles(path)
    if roles is not None and user.role not in roles:
        raise AppError(ErrorCode.FORBIDDEN_ROLE)
    return user
