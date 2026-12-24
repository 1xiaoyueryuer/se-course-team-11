"""智能问答服务设置。

模型中转站的地址、模型名与令牌一律来自环境变量（不写真实值入库、不入仓库）；
令牌未配置时服务可启动，问答如实返回「模型服务未配置」。
"""

from functools import lru_cache

from pydantic import Field

from se_course_common.settings import CommonSettings


class Settings(CommonSettings):
    database_url: str = Field(
        validation_alias="AI_DATABASE_URL",
        description="本服务专用数据库账号连接串（只能访问 ai schema）",
    )
    consultation_base_url: str = Field(
        default="http://127.0.0.1:8003",
        validation_alias="CONSULTATION_BASE_URL",
        description="咨询办理服务地址（读取已办结公开投影，内部令牌调用）",
    )

    # ── 学校模型中转站（OpenAI 兼容）──
    llm_base_url: str = Field(
        default="https://token.nbu.edu.cn/v1",
        validation_alias="AI_LLM_BASE_URL",
        description="模型中转站 base URL（OpenAI 兼容）",
    )
    llm_api_key: str = Field(
        default="",
        validation_alias="AI_LLM_API_KEY",
        description="中转站 Bearer 令牌（只经环境变量提供，绝不入库入仓）",
    )
    llm_chat_model: str = Field(
        default="deepseek-v4.1-flash-1214",
        validation_alias="AI_LLM_CHAT_MODEL",
        description="聊天模型名（8.2 快照中的 DeepSeek 系列候选，实际以中转站为准）",
    )
    llm_embedding_model: str = Field(
        default="bge-m3:latest",
        validation_alias="AI_LLM_EMBEDDING_MODEL",
        description="向量模型名（中转站 embeddings 端点）",
    )
    llm_timeout_seconds: float = Field(
        default=60.0,
        ge=1.0,
        le=300.0,
        validation_alias="AI_LLM_TIMEOUT_SECONDS",
        description="中转站调用超时（QN-08：完整回答目标 ≤30 秒，留余量）",
    )
    embedding_enabled: bool = Field(
        default=True,
        validation_alias="AI_EMBEDDING_ENABLED",
        description="是否启用向量召回（无令牌或禁用时自动退化为 BM25 单路）",
    )

    # ── 检索参数（默认值来自 GitHub 调研结论；门槛需题集校准）──
    retrieval_top_k: int = Field(
        default=5, ge=1, le=20, validation_alias="AI_RETRIEVAL_TOP_K", description="最终送模型的文档数"
    )
    retrieval_candidates: int = Field(
        default=20,
        ge=1,
        le=100,
        validation_alias="AI_RETRIEVAL_CANDIDATES",
        description="每路召回的候选数（BM25 与向量各取这么多再融合）",
    )
    rrf_k: int = Field(
        default=60,
        ge=1,
        le=1000,
        validation_alias="AI_RRF_K",
        description="RRF 常数（Cormack et al. 2009 标准默认 60）",
    )
    retrieval_min_score: float = Field(
        default=0.015,
        gt=0.0,
        le=1.0,
        validation_alias="AI_RETRIEVAL_MIN_SCORE",
        description="RRF 最低分门槛：不足则按无依据拒答，不调用模型",
    )
    semantic_min_similarity: float = Field(
        default=0.45,
        gt=0.0,
        le=1.0,
        validation_alias="AI_SEMANTIC_MIN_SIMILARITY",
        description="语义相关性余弦相似度门槛：低于此值的文档视为语义不相关，即使 RRF 排名靠前也过滤掉（须题集校准）",
    )
    context_max_chars: int = Field(
        default=12000,
        ge=1000,
        le=100000,
        validation_alias="AI_CONTEXT_MAX_CHARS",
        description="送模型上下文的字符上限（超出截断最早的候选）",
    )
    question_max_chars: int = Field(
        default=500,
        ge=1,
        le=2000,
        validation_alias="AI_QUESTION_MAX_CHARS",
        description="单次提问的字符上限",
    )
    chat_rate_per_minute: int = Field(
        default=10,
        ge=1,
        le=1000,
        validation_alias="AI_CHAT_RATE_PER_MINUTE",
        description="每用户每分钟提问上限（内存滑动窗口）",
    )
    upload_dir: str = Field(
        default="uploads/ai",
        validation_alias="AI_UPLOAD_DIR",
        description="导入语料图片的落盘目录（Git 忽略）",
    )

    @property
    def embedding_ready(self) -> bool:
        """向量召回是否可用：显式开关打开且配置了令牌。"""

        return self.embedding_enabled and bool(self.llm_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
