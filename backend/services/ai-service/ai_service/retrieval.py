"""混合检索层：jieba 中文分词 BM25 ＋ 向量召回，RRF 融合。

实现依据（2026-12-24 GitHub 调研，见 F06 架构方案「外部实现调研与路线决定」）：
- BM25 参数 k1=1.5、b=0.75，Lucene 式 IDF；``score>0`` 的文档才参与 RRF，
  避免与查询毫无词面重叠的文档凭空获得融合加分（参照 filing-qa 检索器实现）。
- RRF：``score(d) = Σ 1/(k + rank_i(d))``，k=60（Cormack et al. 2009）。
- 语料仅千级文档：BM25 与向量都在进程内存中，启动时从 ``knowledge_documents``
  装载，无需外部检索服务；导入或索引刷新后整体重建（秒级）。
"""

from __future__ import annotations

import logging
import math
import re
import threading
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

import jieba
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_service.config import Settings
from ai_service.models import KnowledgeDocument

logger = logging.getLogger(__name__)

# jieba 首次分词要加载词典，提前触发一次，避免首个请求多几百毫秒。
jieba.initialize()

_TOKEN_RE = re.compile(r"[\w]+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """jieba 搜索引擎模式分词，去停用空白与单字符噪声，保留字母数字词。"""

    tokens: list[str] = []
    for raw in jieba.cut_for_search(text):
        token = raw.strip().lower()
        if not token or not _TOKEN_RE.fullmatch(token):
            continue
        if len(token) == 1 and not token.isalnum():
            continue
        tokens.append(token)
    return tokens


@dataclass(frozen=True)
class RetrievedDocument:
    """检索命中的一个文档（含来源信息，供引用与前端来源卡片使用）。"""

    document_id: int
    consultation_id: str
    source_type: str
    version: int
    unit_name: str
    title: str
    question_text: str
    reply_text: str
    asked_at: datetime | None
    published_at: datetime | None
    source_url: str
    rrf_score: float
    bm25_rank: int | None = None
    vector_rank: int | None = None
    vector_score: float | None = None

    @property
    def snippet(self) -> str:
        """来源卡片摘要：优先展示部门答复开头，其次提问。"""

        reply = (self.reply_text or "").strip().replace("\n", " ")
        if reply:
            return reply[:120]
        question = (self.question_text or self.title).strip().replace("\n", " ")
        return question[:120]


@dataclass
class _DocRecord:
    document_id: int
    consultation_id: str
    source_type: str
    version: int
    unit_name: str
    title: str
    question_text: str
    reply_text: str
    asked_at: datetime | None
    published_at: datetime | None
    source_url: str
    index_text: str
    embedding: list[float] | None = None
    tokens: list[str] = field(default_factory=list)


class BM25Index:
    """应用层 BM25（内存）。语料千级，重建秒级，无需外部检索服务。"""

    def __init__(self, records: Sequence[_DocRecord], *, k1: float = 1.5, b: float = 0.75) -> None:
        self._k1 = k1
        self._b = b
        self._doc_ids: list[int] = []
        self._doc_len: list[int] = []
        self._term_freqs: list[dict[str, int]] = []
        self._doc_freq: dict[str, int] = defaultdict(int)
        total_len = 0
        for record in records:
            frequencies: dict[str, int] = defaultdict(int)
            for token in record.tokens:
                frequencies[token] += 1
            self._doc_ids.append(record.document_id)
            self._doc_len.append(len(record.tokens))
            self._term_freqs.append(dict(frequencies))
            for token in frequencies:
                self._doc_freq[token] += 1
            total_len += len(record.tokens)
        self._total = len(records)
        self._avgdl = (total_len / self._total) if self._total else 0.0

    def __len__(self) -> int:
        return self._total

    def _idf(self, token: str) -> float:
        """Lucene 式 IDF：``ln(1 + (N - df + 0.5) / (df + 0.5))``，恒为正。"""

        df = self._doc_freq.get(token, 0)
        return math.log(1.0 + (self._total - df + 0.5) / (df + 0.5))

    def search(self, query_tokens: Sequence[str], top_n: int) -> list[tuple[int, float]]:
        """返回 ``(document_id, score)``，仅含 score>0 的文档，按分数降序。"""

        if not self._total or not query_tokens:
            return []
        scores: dict[int, float] = defaultdict(float)
        for token in set(query_tokens):
            idf = self._idf(token)
            if idf <= 0.0:
                continue
            for position, frequencies in enumerate(self._term_freqs):
                tf = frequencies.get(token)
                if not tf:
                    continue
                doc_len = self._doc_len[position] or 1
                denominator = tf + self._k1 * (1.0 - self._b + self._b * doc_len / (self._avgdl or 1.0))
                scores[self._doc_ids[position]] += idf * tf * (self._k1 + 1.0) / denominator
        ranked = sorted(
            ((doc_id, score) for doc_id, score in scores.items() if score > 0.0),
            key=lambda item: (-item[1], item[0]),
        )
        return ranked[:top_n]


class VectorIndex:
    """进程内向量索引：余弦相似度（向量来自中转站 embeddings，维度以返回为准）。"""

    def __init__(self, records: Sequence[_DocRecord]) -> None:
        self._vectors: list[tuple[int, list[float], float]] = []
        for record in records:
            if record.embedding:
                norm = math.sqrt(sum(value * value for value in record.embedding))
                if norm > 0.0:
                    self._vectors.append((record.document_id, record.embedding, norm))

    def __len__(self) -> int:
        return len(self._vectors)

    def search(self, query_vector: Sequence[float], top_n: int) -> list[tuple[int, float]]:
        if not self._vectors or not query_vector:
            return []
        squared = sum(value * value for value in query_vector)
        query_norm = math.sqrt(squared) if squared > 0 else 0.0
        if query_norm == 0.0:
            return []
        scores: list[tuple[int, float]] = []
        for doc_id, vector, norm in self._vectors:
            dot = 0.0
            for left, right in zip(vector, query_vector, strict=False):
                dot += left * right
            scores.append((doc_id, dot / (norm * query_norm)))
        scores.sort(key=lambda item: (-item[1], item[0]))
        return scores[:top_n]


class RetrievalIndex:
    """一次快照的混合检索索引：BM25＋向量（可选）＋RRF 融合。"""

    def __init__(self, records: Sequence[_DocRecord]) -> None:
        self._records: dict[int, _DocRecord] = {record.document_id: record for record in records}
        self._bm25 = BM25Index(records)
        self._vector = VectorIndex(records)

    def __len__(self) -> int:
        return len(self._records)

    @property
    def vector_ready(self) -> bool:
        return len(self._vector) > 0

    def search(
        self,
        query: str,
        *,
        query_vector: Sequence[float] | None = None,
        settings: Settings,
    ) -> list[RetrievedDocument]:
        """混合检索并按 RRF 融合；分数不足门槛的结果由调用方按无依据处理。

        ``query_vector`` 由调用方（异步层）预先通过中转站获取；获取失败时传
        ``None``，本次退化为 BM25 单路检索。
        """

        query_tokens = tokenize(query)
        bm25_ranked = self._bm25.search(query_tokens, settings.retrieval_candidates)

        vector_ranked: list[tuple[int, float]] = []
        vector_scores: dict[int, float] = {}
        if query_vector and self.vector_ready:
            vector_ranked = self._vector.search(query_vector, settings.retrieval_candidates)
            vector_scores = {doc_id: score for doc_id, score in vector_ranked}

        fused = self._reciprocal_rank_fusion(
            {"bm25": bm25_ranked, "vector": vector_ranked}, k=settings.rrf_k
        )
        results: list[RetrievedDocument] = []
        for document_id, score, ranks in fused[: settings.retrieval_top_k]:
            record = self._records.get(document_id)
            if record is None:
                continue
            results.append(
                RetrievedDocument(
                    document_id=record.document_id,
                    consultation_id=record.consultation_id,
                    source_type=record.source_type,
                    version=record.version,
                    unit_name=record.unit_name,
                    title=record.title,
                    question_text=record.question_text,
                    reply_text=record.reply_text,
                    asked_at=record.asked_at,
                    published_at=record.published_at,
                    source_url=record.source_url,
                    rrf_score=score,
                    bm25_rank=ranks.get("bm25"),
                    vector_rank=ranks.get("vector"),
                    vector_score=vector_scores.get(document_id),
                )
            )
        return results

    @staticmethod
    def _reciprocal_rank_fusion(
        ranked_lists: dict[str, list[tuple[int, float]]], *, k: int
    ) -> list[tuple[int, float, dict[str, int | None]]]:
        """RRF：``score(d) = Σ 1/(k + rank_i(d))``，返回按融合分降序的 (id, score, ranks)。"""

        scores: dict[int, float] = defaultdict(float)
        ranks_by_doc: dict[int, dict[str, int | None]] = defaultdict(dict)
        for name, ranked in ranked_lists.items():
            for rank, (document_id, _score) in enumerate(ranked, start=1):
                scores[document_id] += 1.0 / (k + rank)
                ranks_by_doc[document_id][name] = rank
        fused = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        return [(doc_id, score, ranks_by_doc[doc_id]) for doc_id, score in fused]


def load_records(session: Session) -> list[_DocRecord]:
    """从数据库装载全部 active 文档为检索记录。"""

    documents = session.scalars(
        select(KnowledgeDocument).where(KnowledgeDocument.is_active.is_(True)).order_by(
            KnowledgeDocument.id
        )
    ).all()
    records: list[_DocRecord] = []
    for document in documents:
        records.append(
            _DocRecord(
                document_id=document.id,
                consultation_id=document.consultation_id,
                source_type=document.source_type,
                version=document.version,
                unit_name=document.unit_name,
                title=document.title,
                question_text=document.question_text,
                reply_text=document.reply_text,
                asked_at=document.asked_at,
                published_at=document.published_at,
                source_url=document.source_url,
                index_text=document.index_text,
                embedding=(list(document.embedding) if document.embedding else None),
                tokens=tokenize(document.index_text),
            )
        )
    return records


class IndexRegistry:
    """进程内检索索引持有者：启动装载、导入/刷新后重建、查询走当前快照。

    读写用锁保护；重建是「构建新快照→原子替换引用」，查询始终拿一致视图。
    """

    def __init__(self) -> None:
        self._index: RetrievalIndex | None = None
        self._lock = threading.Lock()

    def load(self, session: Session) -> int:
        records = load_records(session)
        index = RetrievalIndex(records)
        with self._lock:
            self._index = index
        logger.info("检索索引已装载：%d 个文档（其中 %d 个有向量）", len(index), _vector_count(index))
        return len(index)

    @property
    def ready(self) -> bool:
        with self._lock:
            return self._index is not None

    def search(
        self,
        query: str,
        *,
        query_vector: Sequence[float] | None,
        settings: Settings,
    ) -> list[RetrievedDocument]:
        with self._lock:
            index = self._index
        if index is None:
            raise RuntimeError("检索索引尚未装载")
        return index.search(query, query_vector=query_vector, settings=settings)


def _vector_count(index: RetrievalIndex) -> int:
    return len(index._vector)  # noqa: SLF001 - 同模块内部统计


def filter_relevant_documents(
    results: Sequence[RetrievedDocument],
    settings: Settings,
) -> list[RetrievedDocument]:
    """语义相关性门槛：过滤掉「仅词面相似、语义不相干」的检索结果。

    - 向量可用（结果带 ``vector_score``）：同时要求 RRF 分数 >= ``retrieval_min_score``
      且余弦相似度 >= ``semantic_min_similarity``。后者是关键——它把 BM25 因词面重叠
      召回、但语义与提问无关的文档挡在模型之外（例如"明天是什么日子"不应命中
      "大闸蟹在哪个日子"）。
    - 向量不可用（BM25 单路）：退化为仅按 RRF 分数过滤（无语义信号可依，属已知降级）。
    """

    vector_ready = any(result.vector_score is not None for result in results)
    relevant: list[RetrievedDocument] = []
    for result in results:
        if result.rrf_score < settings.retrieval_min_score:
            continue
        if vector_ready and (result.vector_score or 0.0) < settings.semantic_min_similarity:
            continue
        relevant.append(result)
    return relevant


# 进程级单例：main.py 的 lifespan 装载，导入脚本与内部刷新接口触发重建。
registry = IndexRegistry()


def embed_missing_documents(
    session: Session,
    *,
    batch_embedder: Callable[[list[str]], list[list[float]]],
    batch_size: int = 16,
    model_name: str,
) -> tuple[int, int]:
    """为缺向量的 active 文档补齐 embedding；返回 (成功数, 失败数)。

    批量调用中转站 embeddings；单批失败只跳过该批文档（下次可重试），不中断整体。
    """

    documents = session.scalars(
        select(KnowledgeDocument)
        .where(KnowledgeDocument.is_active.is_(True))
        .where(KnowledgeDocument.embedding.is_(None))
        .order_by(KnowledgeDocument.id)
    ).all()
    succeeded = 0
    failed = 0
    for start in range(0, len(documents), batch_size):
        batch = documents[start : start + batch_size]
        try:
            vectors = batch_embedder([document.index_text for document in batch])
            if len(vectors) != len(batch):
                raise ValueError("向量返回数量与请求不一致")
        except Exception:  # noqa: BLE001 - 单批失败跳过，不中断
            failed += len(batch)
            logger.warning("embedding 批量调用失败，跳过 %d 个文档", len(batch), exc_info=True)
            continue
        for document, vector in zip(batch, vectors, strict=True):
            document.embedding = [float(value) for value in vector]
            document.embedding_model = model_name
        succeeded += len(batch)
    session.flush()
    return succeeded, failed


def iter_active_documents(session: Session) -> Iterable[KnowledgeDocument]:
    return session.scalars(
        select(KnowledgeDocument).where(KnowledgeDocument.is_active.is_(True)).order_by(
            KnowledgeDocument.id
        )
    )
