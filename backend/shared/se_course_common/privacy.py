"""受限字段的最小暴露。

电话是受限字段：公开接口、日志、审计与通知正文都不得出现完整号码。需要展示或留痕时
一律先经 :func:`mask_phone` 遮挡；真实联系方式只保存在各服务自己的受限字段里。
"""

MASK = "****"
MIN_FOR_TAIL = 7


def mask_phone(value: str | None) -> str | None:
    """把电话号码遮挡成 ``前 3 位****后 4 位``；空值返回 ``None``。

    长度不足以保留尾号时只返回 ``****``，不猜测或补全号码。
    """

    if value is None:
        return None
    compact = value.strip()
    if not compact:
        return None
    if len(compact) < MIN_FOR_TAIL:
        return MASK
    return f"{compact[:3]}{MASK}{compact[-4:]}"
