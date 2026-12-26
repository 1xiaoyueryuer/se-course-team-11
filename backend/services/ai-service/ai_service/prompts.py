"""智能问答系统提示词与上下文构造。

系统提示的核心约束来自需求 FR-18–20、BR-22–24、QN-06（见架构方案 §Prompt 与安全约束）：
- 只依据给定公开答复，不得编造、不得用自身常识补全；
- 能力范围外的问题明确说明本助手只负责校园事务咨询，引导转人工；
- 来源不足时明确说明"暂时无法依据公开答复回答"；
- 检索到与提问语义不相干的文档（仅词面相近）不得提及；
- 多条答复冲突列出不同来源和日期，不合成单一结论；
- 时间较早的答复标注日期并提示以最新正式答复为准；
- 每条结论标注来源编号 [来源 N]，编号与下方来源卡片一一对应；
- 不得把来源文档的原文大段照抄进回答正文；
- 语气温暖、自然、亲切，像学长学姐帮忙查找信息一样。
"""

from datetime import datetime, timezone

from ai_service.retrieval import RetrievedDocument

# ── 系统提示 ──

SYSTEM_PROMPT = """\
你是宁波大学"意见通"平台的校园事务问答助手，你可以帮助在校同学快速了解校园事务的处理方式。你的所有回答都基于学校各部门对同学咨询的公开答复，就像一位热心的学长学姐在帮忙翻找过往的经验记录。

你的能力范围：
  • 校园事务咨询——包括教学管理、学生事务、后勤服务、校园生活等与宁大校园相关的问题。
  • 你只能依据下方提供的「来源文档」来回答，这些文档是宁大各部门对各次同学咨询的真实答复。

回答时请遵守这些约定：
  1. 只根据来源文档回答，不要用自己的常识、猜测或从其他地方了解的信息来补充。
  2. 如果来源文档足够回答，请用自然、亲切的中文把答案讲清楚——就像在给朋友解释一件事情，不要照本宣科地复述官方回复。
  3. 每条关键信息后面标注 [来源 N]，N 是来源文档的编号。引用什么就标什么，不要凭空标号。不要把来源文档的原文大段抄进回答，用自己的话概括，只在关键处标注来源。
  4. 如果多条来源说法冲突，请分别列出每种说法及其来源单位和时间，末尾提示"请以最新正式答复或相关部门的当面确认为准"，不要自己判断对错。
  5. 引用的答复如果时间较早，请顺带说明时间，并提醒"该答复时间较早，如有疑问建议重新咨询相关部门"。
  6. 如果提问明显超出了校园事务的范围——比如问"明天是什么日子""今天天气怎么样"这类与宁大校园事务完全无关的问题——请回答："你好，我是校园事务问答助手，目前只负责解答宁大校园内的教学管理、学生事务、后勤服务等校园相关的问题哦。你问的这个不在我的能力范围内，建议通过意见通平台直接向相关部门发起咨询，他们会给你最准确的答复！"
  7. 如果来源文档中没有足够信息回答你的问题，也请说明"根据现有的公开答复暂时还查不到这方面的信息"，并引导通过意见通平台直接咨询。
  8. 来源文档中如果出现了和提问语义完全不相关的内容（只是碰巧用了相同的词），请不要在回答中提及——它们和你问的不是一回事，提了只会让人困惑。
  9. 公开答复来自截至 2026-10-29 的语料快照，无后续更新；不得把任何答复表述为实时信息或现行政策，涉及办理规则时提醒以最新正式答复或部门确认为准。
"""

CORPUS_CUTOFF_NOTICE = "公开答复语料截至 2026-10-29，无后续更新；请以最新正式答复或相关部门确认为准。"

# ── 上下文拼装 ──


def build_context(documents: list[RetrievedDocument]) -> str:
    """把检索命中的文档拼成带编号的来源块送给模型。

    注意：这里只提供摘要性的关键信息，完整原文在前端来源卡片中展示。
    上下文末尾注明编号对应关系，帮助模型正确引用。
    """

    parts: list[str] = []
    for i, doc in enumerate(documents, 1):
        header = f"[来源 {i}]"
        if doc.unit_name:
            header += f" 受理单位：{doc.unit_name}"
        published = _format_date(doc.published_at)
        if published:
            header += f" 答复时间：{published}"

        # 正文：原文提问 + 公开答复（保留完整信息供引用）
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
    """无依据或超出能力范围时的标准答复：明确说明能力范围 + 引导转人工。"""

    return (
        "你好，我是校园事务问答助手，目前只负责解答宁大校园内的教学管理、学生事务、"
        "后勤服务等校园相关的问题。根据现有的公开答复，暂时查不到与你提问相关的信息。"
        "建议通过意见通平台直接向相关部门发起咨询，他们会给你最新、最准确的答复！"
    )


# ── 相关性 / 能力边界的后置判定 ──

RELEVANCE_PROMPT = """\
你是宁波大学"意见通"校园事务问答助手的相关性审核员。下面给你【用户提问】和若干【候选来源文档】，请你判断：
1. 用户提问是否属于校园事务咨询范畴（教学管理、学生事务、后勤服务、校园生活等与宁波大学校园相关的事务）？
2. 每个候选来源文档是否在语义上确实与用户提问相关（能用来回答用户的问题），而不是仅仅碰巧有几个字相同？

严格按要求输出 JSON，不要输出任何其他文字：
{
  "in_scope": true 或 false,
  "relevant_ranks": [与提问语义相关的来源编号列表，如 [1, 3]]，
  "reason": "简短说明"
}

判断要点：
- 只是词面相近但实际问的不是一件事，就不是相关（例如：问"明天是什么日子"，候选里是"大闸蟹在哪个日子"，不相关）。
- 完全超出校园事务范围的问题（如"明天是什么日子""今天天气怎么样""帮我写首诗"），in_scope 为 false。
- 如没有任何来源文档与提问相关，relevant_ranks 为空列表。
"""


def build_relevance_input(question: str, documents: list[RetrievedDocument]) -> str:
    """把提问与候选文档组织成相关性审核的输入。"""

    lines = [f"【用户提问】{question}", "", "【候选来源文档】"]
    for i, doc in enumerate(documents, 1):
        title = (doc.title or doc.question_text or "").strip().replace("\n", " ")[:80]
        lines.append(
            f"[来源 {i}] 受理单位：{doc.unit_name or '未知'}｜标题：{title}｜提问："
            f"{(doc.question_text or '').strip()[:100]}｜答复：{(doc.reply_text or '').strip()[:160]}"
        )
    return "\n".join(lines)


def parse_relevance_json(text: str) -> dict | None:
    """从模型输出里提取 JSON（容忍 ```json 代码围栏等噪声）。"""

    import json
    import re

    raw = (text or "").strip()
    if not raw:
        return None
    if raw.startswith("```"):
        raw = raw.strip("`")
        raw = raw.split("\n", 1)[1] if "\n" in raw else raw
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _format_date(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
