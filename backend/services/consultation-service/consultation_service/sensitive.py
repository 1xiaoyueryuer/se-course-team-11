"""敏感信息自动识别（FR-21 前半）：只产生提示线索，不修改任何内容。

识别范围以文本为主：手机号、身份证号、学号／工号、邮箱。返回值只携带类型、位置与
遮挡后的片段，供管理员人工确认；调用方负责持久化提示记录并在管理员确认后才修改公开版本。
"""

from __future__ import annotations

import re

# 匹配顺序：先身份证号，再手机号，最后学号／工号与邮箱；被前面命中的区间不重复标记。
_ID_CARD = re.compile(
    r"(?<![0-9A-Za-z])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])"
    r"(?:0[1-9]|[12]\d|3[01])\d{3}[0-9Xx](?![0-9A-Za-z])"
)
_PHONE = re.compile(r"(?<!\d)1[3-9]\d(?:[-\s]?\d{4}){2}(?!\d)")
_STUDENT_NO = re.compile(r"(?<![0-9A-Za-z])(?:[A-Za-z]{1,4}\d{6,12}|\d{8,12})(?![0-9A-Za-z])")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

_LABELS = {
    "id_card": "身份证号",
    "phone": "手机号",
    "student_no": "学号／工号",
    "email": "邮箱",
}


def _mask_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    if len(digits) >= 7:
        return f"{digits[:3]}****{digits[-4:]}"
    return "*" * len(digits)


def _mask_id_card(value: str) -> str:
    if len(value) >= 8:
        return f"{value[:4]}{'*' * (len(value) - 8)}{value[-4:]}"
    return "*" * len(value)


def _mask_student_no(value: str) -> str:
    if len(value) >= 5:
        return f"{value[:2]}{'*' * (len(value) - 4)}{value[-2:]}"
    return "*" * len(value)


def _mask_email(value: str) -> str:
    local, _, domain = value.partition("@")
    head = local[:1] or "*"
    return f"{head}{'*' * max(1, len(local) - 1)}@{domain}"


def _mask(kind: str, value: str) -> str:
    if kind == "phone":
        return _mask_phone(value)
    if kind == "id_card":
        return _mask_id_card(value)
    if kind == "student_no":
        return _mask_student_no(value)
    if kind == "email":
        return _mask_email(value)
    return "*" * len(value)


def detect_sensitive(text: str | None) -> list[dict[str, object]]:
    """返回疑似敏感信息列表（按出现位置排序），不修改原文。"""

    if not text:
        return []
    occupied: list[tuple[int, int]] = []
    found: list[dict[str, object]] = []

    patterns = (
        ("id_card", _ID_CARD),
        ("phone", _PHONE),
        ("email", _EMAIL),
        ("student_no", _STUDENT_NO),
    )
    for kind, pattern in patterns:
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(not (end <= left or start >= right) for left, right in occupied):
                continue
            occupied.append((start, end))
            found.append(
                {
                    "type": kind,
                    "label": _LABELS[kind],
                    "start": start,
                    "end": end,
                    "snippet": _mask(kind, match.group(0)),
                }
            )
    found.sort(key=lambda item: (int(item["start"]), int(item["end"])))
    return found
