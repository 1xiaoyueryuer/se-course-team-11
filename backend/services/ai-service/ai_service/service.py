"""简易智能问答：在平台已办结并公开的咨询答复中做关键词检索。

当前版本不调用外部模型，也不使用模型常识补全；只返回检索到的公开答复与来源。
无匹配时明确说明无法回答并引导转人工；不编造内容，不读取未公开或内部数据。
"""

from __future__ import annotations

import re
from typing import Any

from se_course_common.internal import InternalClient

NOTICE = "当前为简易检索版（未接入大模型），只依据平台已办结公开答复回答，不编造内容。"
NO_BASIS_ANSWER = (
    "暂未在平台已办结公开答复中找到与您问题相关的依据，因此无法回答该问题。"
    "建议您点击“转人工提问”，将问题提交给相关部门获取正式答复。"
)

STOPWORDS = {
    "什么",
    "怎么",
    "如何",
    "可以",
    "请问",
    "我想",
    "了解",
    "关于",
    "相关",
    "问题",
    "一下",
    "哪些",
    "哪里",
    "是否",
    "这个",
    "那个",
    "我们",
    "你们",
    "他们",
    "以及",
    "还是",
    "或者",
    "需要",
    "应该",
    "能否",
    "有没有",
    "怎么办",
    "怎么办理",
    "如何办理",
    "咨询",
    "办理",
}


def _normalize(text: str) -> str:
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", " ", text.lower())


def _terms(question: str) -> list[str]:
    """提取用于子串匹配的候选词：整段、2／3 字滑窗与英文数字词。"""

    terms: set[str] = set()
    for chunk in _normalize(question).split():
        if not chunk:
            continue
        if re.fullmatch(r"[\u4e00-\u9fff]+", chunk):
            if 2 <= len(chunk) <= 12:
                terms.add(chunk)
            for size in (2, 3):
                for index in range(len(chunk) - size + 1):
                    terms.add(chunk[index : index + size])
        elif len(chunk) >= 2:
            terms.add(chunk)
    return sorted(term for term in terms if term not in STOPWORDS and len(term) >= 2)


def _shorten(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "…"


def _rank_items(question: str, items: list[dict[str, Any]]) -> list[tuple[int, dict[str, Any]]]:
    terms = _terms(question)
    if not terms:
        return []
    ranked: list[tuple[int, dict[str, Any]]] = []
    for item in items:
        answer = str(item.get("answer") or "").strip()
        if not answer:
            continue
        question_text = _normalize(str(item.get("question") or ""))
        answer_text = _normalize(answer)
        score = 0
        for term in terms:
            if term in question_text:
                score += len(term) * 2
            elif term in answer_text:
                score += len(term)
        if score > 0:
            ranked.append((score, item))
    ranked.sort(
        key=lambda pair: (pair[0], str(pair[1].get("closed_at") or "")),
        reverse=True,
    )
    return ranked


def answer_question(consultation: InternalClient, question: str) -> dict[str, Any]:
    payload = consultation.get_json(
        "/internal/consultations/public-projections", params={"limit": 100}
    )
    items = payload.get("items", []) if isinstance(payload, dict) else []
    ranked = _rank_items(question, items)
    if not ranked:
        return {
            "mode": "no_basis",
            "ai_generated": False,
            "answer": NO_BASIS_ANSWER,
            "citations": [],
            "notice": NOTICE,
        }

    top_score = ranked[0][0]
    selected = [item for score, item in ranked[:3] if score >= max(1, top_score * 0.5)]
    lines: list[str] = []
    citations: list[dict[str, Any]] = []
    for index, item in enumerate(selected, start=1):
        answer = str(item.get("answer") or "").strip()
        question_text = str(item.get("question") or "").strip()
        date = str(item.get("closed_at") or "")[:10]
        unit_name = str(item.get("unit_name") or "受理单位")
        lines.append(
            f"【来源 {index}】{unit_name}（{date or '日期未知'}）对"
            f"“{_shorten(question_text, 40)}”的公开答复：\n{_shorten(answer, 800)}"
        )
        citations.append(
            {
                "consultation_id": int(item["consultation_id"]),
                "question": question_text,
                "answer": _shorten(answer, 800),
                "unit_name": item.get("unit_name"),
                "topic_name": item.get("topic_name"),
                "closed_at": item.get("closed_at"),
            }
        )

    answer_text = (
        "根据平台已办结公开咨询的正式答复，为您找到以下相关内容：\n\n"
        + "\n\n".join(lines)
        + "\n\n以上内容仅引用平台公开答复，具体请以相关部门最新正式答复为准。"
    )
    return {
        "mode": "simple_retrieval",
        "ai_generated": False,
        "answer": answer_text,
        "citations": citations,
        "notice": NOTICE,
    }
