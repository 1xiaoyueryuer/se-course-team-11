"""请求契约。

响应视图在 ``service.py`` 里按白名单构造（不把 ORM 对象直接返回），
因此这里只声明写请求的字段与约束。
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# 正文与消息长度按需求：正文最多 1000 字，最少 10 字；回复类内容放宽到 2000 字。
Content = Annotated[str, Field(min_length=10, max_length=1000)]
MessageBody = Annotated[str, Field(min_length=1, max_length=1000)]
ReplyBody = Annotated[str, Field(min_length=2, max_length=2000)]
ShortBody = Annotated[str, Field(min_length=2, max_length=500)]
Reason = Annotated[str, Field(min_length=4, max_length=200)]
VISIBILITY = Literal["public", "restricted"]
TYPE = Literal["consultation", "suggestion", "complaint", "repair"]


class Request(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class ConsultationCreateRequest(Request):
    type: TYPE
    topic_id: int = Field(gt=0)
    unit_id: int = Field(gt=0)
    content: Content
    image_ids: list[int] = Field(default_factory=list, max_length=3)
    visibility: VISIBILITY
    identity_visible_to_unit: bool = True
    identity_visible_to_students: bool = False
    phone_included: bool = False
    # 公开范围等易误选项必须二次确认，客户端不能靠隐藏按钮绕过。
    confirm_visibility: Literal[True]


class ConsultationUpdateRequest(Request):
    content: Content | None = None
    image_ids: list[int] | None = Field(default=None, max_length=3)
    visibility: VISIBILITY | None = None
    identity_visible_to_unit: bool | None = None
    identity_visible_to_students: bool | None = None
    phone_included: bool | None = None
    expected_version: int | None = Field(default=None, ge=1)
    reason: Reason | None = None


class CancelRequest(Request):
    reason: Reason
    expected_version: int | None = Field(default=None, ge=1)


class MessageRequest(Request):
    content: MessageBody
    image_ids: list[int] = Field(default_factory=list, max_length=3)
    expected_version: int | None = Field(default=None, ge=1)


class ClaimRequest(Request):
    expected_version: int | None = Field(default=None, ge=1)


class TransferRequest(Request):
    target_user_id: int = Field(gt=0)
    reason: Reason
    expected_version: int | None = Field(default=None, ge=1)


class SupplementRequest(Request):
    content: ShortBody
    expected_version: int | None = Field(default=None, ge=1)


class ProgressRequest(Request):
    content: ShortBody
    public_body: ShortBody | None = None
    expected_version: int | None = Field(default=None, ge=1)


class FinalReplyRequest(Request):
    content: ReplyBody
    public_body: ReplyBody | None = None
    expected_version: int | None = Field(default=None, ge=1)


class WithdrawReplyRequest(Request):
    reason: Reason
    expected_version: int | None = Field(default=None, ge=1)


class ContactRecordRequest(Request):
    method: Literal["phone", "sms", "email", "onsite", "other"]
    result: ShortBody
    is_public: bool = False
    expected_version: int | None = Field(default=None, ge=1)


class EvaluationRequest(Request):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)
    is_public: bool = False
    expected_version: int | None = Field(default=None, ge=1)


class RectificationRequest(Request):
    description: ShortBody
    expected_version: int | None = Field(default=None, ge=1)


class ResolveRequest(Request):
    expected_version: int | None = Field(default=None, ge=1)


class CloseRequest(Request):
    note: ShortBody | None = None
    expected_version: int | None = Field(default=None, ge=1)


class AdminAssignRequest(Request):
    target_user_id: int = Field(gt=0)
    reason: Reason
    expected_version: int | None = Field(default=None, ge=1)


class AutoSupervisionRequest(Request):
    consultation_id: int = Field(gt=0)
    stage_no: int = Field(ge=0)
    rule_version: int = Field(ge=1)
    at: datetime | None = None


class AdminDirectUpdateRequest(Request):
    content: Content | None = None
    visibility: VISIBILITY | None = None
    identity_visible_to_unit: bool | None = None
    identity_visible_to_students: bool | None = None
    reason: Reason
    expected_version: int | None = Field(default=None, ge=1)


class AdminCloseRequest(Request):
    reason: Reason
    note: ShortBody | None = None
    expected_version: int | None = Field(default=None, ge=1)


class AdminVoidRequest(Request):
    reason: Reason
    expected_version: int | None = Field(default=None, ge=1)


class FaqNominationRequest(Request):
    consultation_id: int = Field(gt=0)
    reason: Reason


class FaqDecisionRequest(Request):
    status: Literal["approved", "rejected"]
    decision_reason: Reason


class PrivacyRequestCreate(Request):
    consultation_id: int = Field(gt=0)
    request_type: Literal["redact", "visibility_change"]
    reason: Reason


class PrivacyWithdrawRequest(Request):
    """申请人撤回待审批隐私申请；无业务字段，保留幂等键与统一请求体。"""


class PrivacyDecisionRequest(Request):
    status: Literal["approved", "rejected"]
    decision_reason: Reason
    # 批准打码时必须给出遮挡后的公开版本正文。
    redacted_content: str | None = Field(default=None, min_length=1, max_length=1000)
    # 可选：批准打码时同步更新公开阶段进展与最终答复；未提供时按敏感模式自动遮挡。
    redacted_progress: dict[
        int, Annotated[str, Field(min_length=1, max_length=2000)]
    ] | None = None
    redacted_final_reply: str | None = Field(default=None, min_length=1, max_length=2000)


class SensitiveRedactRequest(Request):
    """管理员确认打码：填写遮挡后的公开文本与原因。"""

    redacted_content: str = Field(min_length=1, max_length=2000)
    reason: Reason


class SensitiveReasonRequest(Request):
    """管理员转受限或忽略提示时填写原因。"""

    reason: Reason


class SensitivePublicTextRequest(Request):
    """确认打码后再次修改当前公开文本。"""

    public_text: str = Field(min_length=1, max_length=2000)
    reason: Reason
