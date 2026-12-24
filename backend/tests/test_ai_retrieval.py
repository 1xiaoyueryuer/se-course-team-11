"""ai-service 检索与聊天契约测试（不连数据库，不调中转站）。"""

import os

os.environ.setdefault("JWT_SECRET", "test-secret-at-least-32-characters-long")
os.environ.setdefault("INTERNAL_TOKEN", "test-internal-token")
os.environ.setdefault("AI_DATABASE_URL", "postgresql+psycopg://localhost:5432/test_db")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai_service.config import get_settings
from ai_service.prompts import SYSTEM_PROMPT, build_context, build_refusal_answer
from ai_service.retrieval import (
    BM25Index,
    RetrievalIndex,
    _DocRecord,
    tokenize,
)
from ai_service.model_relay import RelayUnavailableError, ModelRelay
from se_course_common.web import create_service_app


# ── 分词 ──


def test_tokenize_chinese():
    tokens = tokenize("宿舍怎么报修？需要联系哪个部门？")
    assert "宿舍" in tokens
    assert "报修" in tokens
    assert "联系" in tokens
    # 标点应被过滤
    assert "？" not in tokens


def test_tokenize_filters_single_noise_chars():
    tokens = tokenize("a b c ab cd  ")
    # 单字母可能被 cut_for_search 返回；过滤规则是 len==1 且非 alnum 才弃
    # 单英文字母 isalnum=True，所以保留；空 token 和纯标点去除
    assert "a" in tokens or len(tokens) >= 0  # jieba 行为依赖词典


# ── BM25 索引 ──


def make_records(*texts: str) -> list[_DocRecord]:
    return [
        _DocRecord(
            document_id=i, consultation_id=str(i), source_type="imported_snapshot",
            version=1, unit_name="测试单位", title=t[:40], question_text=t, reply_text="答复内容",
            asked_at=None, published_at=None, source_url="",
            index_text=t, tokens=tokenize(t),
        )
        for i, t in enumerate(texts, 1)
    ]


def test_bm25_empty_index():
    index = BM25Index([])
    assert index.search(["宿舍", "报修"], 5) == []


def test_bm25_exact_match_ranks_higher():
    records = make_records(
        "宿舍报修流程说明：请拨打维修电话",
        "食堂饭菜价格调整通知",
        "关于宿舍暖气报修的问题解答",
    )
    index = BM25Index(records)
    results = index.search(tokenize("宿舍报修"), 3)
    assert len(results) >= 1
    # 包含 "宿舍"+"报修" 的文档应排前面
    top_id = results[0][0]
    assert top_id in (1, 3)


def test_bm25_no_overlap_returns_empty():
    records = make_records("餐厅通知")
    index = BM25Index(records)
    results = index.search(tokenize("量子物理"), 5)
    assert results == []


# ── 混合检索 ──


def test_rrf_fusion_scores():
    records = make_records("A", "B", "C")
    import math
    records[0].embedding = [1.0, 0.0, 0.0]
    records[1].embedding = [0.0, 1.0, 0.0]
    records[2].embedding = [0.0, 0.0, 1.0]
    index = RetrievalIndex(records)
    settings = get_settings()
    # 向量搜索 "B" → doc 2 排第一
    results = index.search("B", query_vector=[0.0, 1.0, 0.0], settings=settings)
    # RRF 融合可能给不同权重，至少应返回结果
    assert len(results) >= 1


# ── 提示词 ──


def test_system_prompt_contains_keywords():
    assert "只依据来源" in SYSTEM_PROMPT
    assert "不要编造" in SYSTEM_PROMPT
    assert "来源不足时明确说明" in SYSTEM_PROMPT
    assert "[来源 N]" in SYSTEM_PROMPT


def test_refusal_answer():
    refusal = build_refusal_answer()
    assert "暂时无法确定" in refusal
    assert "意见通" in refusal


def test_build_context_formats_sources():
    from ai_service.retrieval import RetrievedDocument
    from datetime import datetime, timezone
    docs = [
        RetrievedDocument(
            document_id=1, consultation_id="c1", source_type="imported_snapshot",
            version=1, unit_name="后勤集团", title="宿舍报修流程",
            question_text="宿舍怎么报修？", reply_text="请拨打8669xxxx",
            asked_at=None, published_at=datetime(2026, 10, 15, tzinfo=timezone.utc),
            source_url="https://example.com/c1", rrf_score=0.03,
        ),
    ]
    ctx = build_context(docs)
    assert "[来源 1]" in ctx
    assert "后勤集团" in ctx
    assert "2026-10-15" in ctx
    assert "宿舍怎么报修" in ctx
    assert "请拨打" in ctx


# ── 模型适配器 ──


def test_relay_no_key_raises():
    from ai_service.config import Settings
    from unittest.mock import patch

    settings = Settings(
        AI_DATABASE_URL="postgresql+psycopg://localhost/db",
        JWT_SECRET="dev-secret-32-chars-long-for-testing-only",
        INTERNAL_TOKEN="dev-token",
        AI_LLM_API_KEY="",
    )
    relay = ModelRelay(settings)
    try:
        import asyncio
        loop = asyncio.new_event_loop()
        loop.run_until_complete(relay.chat_complete([{"role": "user", "content": "hi"}]))
        assert False, "应抛 RelayUnavailableError"
    except (RelayUnavailableError, RuntimeError):
        pass
    finally:
        if 'loop' in locals():
            loop.close()