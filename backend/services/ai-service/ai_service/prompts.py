"""智能问答系统提示词与上下文构造。

系统提示的核心约束来自需求 FR-18–20、BR-22–24、QN-06（见架构方案 §Prompt 与安全约束）：
- 只依据给定公开答复，不得编造、不得用自身常识补全；
- 来源不足时明确说明"暂时无法依据公开答复回答"；
- 多条答复冲突列出不同来源和日期，不合成单一结论；
- 对时间较早的答复显示日期并提示以最新正式答复/单位确认为准；
- 每条结论标注来源编号（对应实际命中的文档，后端映射保存，模型不能自造链接）；
- 语气友善、简洁，不用官僚套话。
"""

from datetime import datetime, timezone

from ai_service.retrieval import RetrievedDocument

# ── 系统提示 ──

SYSTEM_PROMPT = """\
你是宁波大学"意见通"平台的智能问答助手。你的任务是根据学校各部门对同学咨询的公开答复，帮助在校同学快速了解校园事务的处理方式。

请严格遵守以下规则：

1. **只依据来源回答**：只能使用下面提供的"来源文档"中的公开答复内容来回答问题，**绝对不能**用自己的常识、猜测或从其他渠道获知的信息补全答案。
2. **来源不足时明确说明**：如果提供的来源中没有足够信息来回答用户的问题，请如实说"根据现有的公开答复，暂时无法确定这方面的信息，建议你通过意见通平台直接咨询相关部门获取最新答复"，**不要编造或含糊其辞**。
3. **逐条标注来源**：回答中的每条关键结论后面都要标注来源编号，格式为 `[来源 N]`（N 是来源文档的编号）。
4. **冲突时列出各方说法**：如果多条来源的说法存在冲突，请分别列出每种说法及其来源、答复单位和答复日期，末尾提示"请以最新正式答复或相关部门的当面确认为准"，不要自行判断哪种说法正确。
5. **标注答复时间**：引用某条答复时，顺带说明答复的时间，以便同学判断时效性。对于较早的答复，可提示"该答复时间较早，如有疑问建议重新咨询相关部门"。
6. **语气友善简洁**：用亲切、易懂的中文回答，像学长学姐在帮忙查找信息一样。避免冗长啰嗦。
7. **不处理敏感信息**：系统已经自动过滤了电话号码等个人敏感信息。如果用户问题中包含这类信息，请忽略并正常回答问题。
"""

# ── 上下文拼装 ──


def build_context(documents: list[RetrievedDocument]) -> str:
    """把检索命中的文档拼成带编号的来源块送给模型。"""

    parts: list[str] = []
    for i, doc in enumerate(documents, 1):
        # 来源头部：单位 + 日期
        header = f"[来源 {i}]"
        if doc.unit_name:
            header += f" 受理单位：{doc.unit_name}"
        published = _format_date(doc.published_at)
        if published:
            header += f" 答复时间：{published}"

        # 正文：原文提问 + 公开答复
        body_parts = []
        question = (doc.question_text or "").strip()
        if question:
            body_parts.append(f"【同学咨询】{question}")
        reply = (doc.reply_text or "").strip()
        if reply:
            body_parts.append(f"【部门答复】{reply}")

        if not body_parts:
            body_parts.append("（无正文内容）")

        parts.append(f"{header}\n\n" + "\n\n".join(body_parts))

    return "\n\n---\n\n".join(parts)


def build_refusal_answer() -> str:
    """无依据时的标准答复：说明原因 + 引导转人工。"""

    return (
        "根据现有的公开答复，暂时无法确定这方面的信息。"
        "建议你通过意见通平台直接向相关部门发起咨询，获取最新、最准确的答复。"
    )


def _format_date(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")