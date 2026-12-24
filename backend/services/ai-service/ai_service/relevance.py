"""语义相关性 / 能力边界审核（调用中转站做一次轻量判定）。

用于回答前的兜底：即使检索候选仅因词面相似被召回，也由模型先判断
「用户问题是否属于校园事务范围」「哪些候选语义上真的相关」，
不相关的候选一律不送进回答生成，也不作为来源引用。
"""

from __future__ import annotations

import logging

from ai_service.model_relay import ModelRelay, RelayError
from ai_service.prompts import (
    RELEVANCE_PROMPT,
    build_relevance_input,
    parse_relevance_json,
)
from ai_service.retrieval import RetrievedDocument

logger = logging.getLogger(__name__)


async def verify_relevance(
    relay: ModelRelay,
    question: str,
    documents: list[RetrievedDocument],
) -> tuple[bool, list[RetrievedDocument]]:
    """返回 (in_scope, 相关文档列表)。

    - 审核调用失败时保守处理：视为 in_scope 未知 → 保留原文档（避免误拒正常问题），
      但 in_scope 返回 True 让回答流程继续，由生成提示词再兜底要求如实拒答。
    - 审核结果明确 in_scope=False 时，返回 (False, [])。
    - relevant_ranks 里没有的文档一律剔除（不送模型、不引用）。
    """

    if not documents:
        return True, []

    try:
        raw = await relay.chat_complete(
            [
                {"role": "system", "content": RELEVANCE_PROMPT},
                {"role": "user", "content": build_relevance_input(question, documents)},
            ],
            temperature=0.0,
            max_tokens=400,
        )
    except RelayError:
        logger.warning("相关性审核调用失败，保守放行候选中已通过相似度门槛的文档", exc_info=True)
        return True, documents

    data = parse_relevance_json(raw)
    if data is None:
        logger.warning("相关性审核返回无法解析：%.200s", raw)
        return True, documents

    in_scope = bool(data.get("in_scope", True))
    if not in_scope:
        return False, []

    ranks = data.get("relevant_ranks", [])
    if not isinstance(ranks, list):
        return True, documents

    kept: list[RetrievedDocument] = []
    for rank in ranks:
        try:
            index = int(rank) - 1
        except (TypeError, ValueError):
            continue
        if 0 <= index < len(documents):
            doc = documents[index]
            if doc not in kept:
                kept.append(doc)
    return True, kept
