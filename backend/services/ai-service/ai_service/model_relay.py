"""学校模型中转站适配层（OpenAI 兼容）。

- 聊天：``POST {base_url}/chat/completions``，Bearer 鉴权，支持 ``stream:true`` SSE 透传
  （``data:`` 行＋``[DONE]`` 结束标记，参照 filing-qa 生成器的流式实现）。
- 向量：``POST {base_url}/embeddings``，批量请求 ``input`` 传文本数组。
- 失败处理（QN-07）：超时／网络错误／非 2xx／空响应都抛 ``RelayError`` 子类，
  不自动重试、不编造内容；上层把异常转成可读提示并保留人工入口。
- 令牌只经环境变量进入本模块；日志不打印令牌、不打印问题与片段原文。
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Sequence

import httpx

from ai_service.config import Settings

logger = logging.getLogger(__name__)


class RelayError(RuntimeError):
    """中转站调用失败的基类；消息可直接用于用户提示。"""


class RelayUnavailableError(RelayError):
    """未配置令牌或网络不可达：服务端明确提示，不用假数据冒充回答。"""


class RelayTimeoutError(RelayError):
    """调用超时。"""


class RelayResponseError(RelayError):
    """返回了错误状态、非法 JSON、空内容或结构不符。"""


class ModelRelay:
    """中转站异步客户端；一个进程一个实例，随应用生命周期复用连接。"""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.AsyncClient(
            base_url=settings.llm_base_url.rstrip("/"),
            headers={
                "Authorization": f"Bearer {settings.llm_api_key}",
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=5.0),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def _require_key(self) -> None:
        if not self._settings.llm_api_key.strip():
            raise RelayUnavailableError("模型服务未配置调用令牌，暂时无法生成回答")

    # ── 聊天 ──

    def _chat_payload(
        self, messages: Sequence[dict], *, stream: bool, temperature: float, max_tokens: int
    ) -> dict:
        return {
            "model": self._settings.llm_chat_model,
            "messages": list(messages),
            "stream": stream,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

    async def chat_complete(
        self,
        messages: Sequence[dict],
        *,
        temperature: float = 0.3,
        max_tokens: int = 1200,
    ) -> str:
        """非流式聊天补全，返回完整回答文本。"""

        self._require_key()
        payload = self._chat_payload(
            messages, stream=False, temperature=temperature, max_tokens=max_tokens
        )
        data = await self._post_json("/chat/completions", payload)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RelayResponseError("模型返回内容格式异常") from exc
        if not isinstance(content, str) or not content.strip():
            raise RelayResponseError("模型返回了空回答")
        return content.strip()

    async def chat_stream(
        self,
        messages: Sequence[dict],
        *,
        temperature: float = 0.3,
        max_tokens: int = 1200,
    ) -> AsyncIterator[str]:
        """流式聊天补全：逐段产出回答文本增量。

        上游按 OpenAI SSE 协议发送 ``data: {json}`` 行并以 ``data: [DONE]`` 结束；
        每行的 ``choices[0].delta.content`` 即增量文本。
        """

        self._require_key()
        payload = self._chat_payload(
            messages, stream=True, temperature=temperature, max_tokens=max_tokens
        )
        try:
            async with self._client.stream("POST", "/chat/completions", json=payload) as response:
                if response.status_code != 200:
                    body = (await response.aread()).decode("utf-8", errors="replace")[:300]
                    logger.warning(
                        "中转站聊天接口返回 %s：%.300s", response.status_code, body
                    )
                    raise RelayResponseError("模型服务返回错误，暂时无法生成回答")
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if not chunk or chunk == "[DONE]":
                        if chunk == "[DONE]":
                            break
                        continue
                    try:
                        delta = json.loads(chunk)["choices"][0].get("delta", {})
                    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                        continue
                    piece = delta.get("content")
                    if piece:
                        yield piece
        except httpx.TimeoutException as exc:
            raise RelayTimeoutError("模型服务响应超时，请稍后重试") from exc
        except RelayError:
            raise
        except httpx.HTTPError as exc:
            logger.warning("中转站聊天调用失败：%s", exc.__class__.__name__)
            raise RelayUnavailableError("无法连接模型服务，请稍后重试") from exc

    # ── 向量 ──

    async def embed_query(self, text: str) -> list[float]:
        """单条文本向量（检索查询用）。失败向上抛，由调用方决定是否退化 BM25。"""

        return (await self.embed_texts([text]))[0]

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """批量文本向量（导入语料补齐向量用）。"""

        self._require_key()
        data = await self._post_json(
            "/embeddings",
            {"model": self._settings.llm_embedding_model, "input": list(texts)},
        )
        try:
            rows = data["data"]
            vectors = [None] * len(texts)  # type: ignore[list-item]
            for row in rows:
                vectors[int(row["index"])] = [float(value) for value in row["embedding"]]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RelayResponseError("向量返回内容格式异常") from exc
        if len(vectors) != len(texts) or any(v is None for v in vectors):
            raise RelayResponseError("向量返回数量与请求不一致")
        return vectors

    async def _post_json(self, path: str, payload: dict) -> dict:
        try:
            response = await self._client.post(path, json=payload)
        except httpx.TimeoutException as exc:
            raise RelayTimeoutError("模型服务响应超时，请稍后重试") from exc
        except httpx.HTTPError as exc:
            logger.warning("中转站 %s 调用失败：%s", path, exc.__class__.__name__)
            raise RelayUnavailableError("无法连接模型服务，请稍后重试") from exc
        if response.status_code in (401, 403):
            logger.warning("中转站 %s 返回 %s（令牌无效或过期）", path, response.status_code)
            raise RelayUnavailableError("模型服务令牌无效，请联系管理员")
        if response.status_code == 429:
            raise RelayResponseError("模型服务限流，请稍后重试")
        if response.status_code != 200:
            logger.warning("中转站 %s 返回 %s", path, response.status_code)
            raise RelayResponseError("模型服务返回错误，请稍后重试")
        try:
            return response.json()
        except ValueError as exc:
            raise RelayResponseError("模型服务返回了无法解析的内容") from exc


def embed_texts_sync(settings: Settings, texts: Sequence[str]) -> list[list[float]]:
    """同步批量向量（导入脚本用；服务端走异步 ``ModelRelay.embed_texts``）。"""

    if not settings.llm_api_key.strip():
        raise RelayUnavailableError("模型服务未配置调用令牌，无法生成向量")
    try:
        response = httpx.post(
            f"{settings.llm_base_url.rstrip('/')}/embeddings",
            headers={
                "Authorization": f"Bearer {settings.llm_api_key}",
                "Content-Type": "application/json",
            },
            json={"model": settings.llm_embedding_model, "input": list(texts)},
            timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=5.0),
        )
    except httpx.TimeoutException as exc:
        raise RelayTimeoutError("向量服务响应超时") from exc
    except httpx.HTTPError as exc:
        raise RelayUnavailableError("无法连接向量服务") from exc
    if response.status_code != 200:
        raise RelayResponseError(f"向量服务返回错误（{response.status_code}）")
    data = response.json()
    vectors: list[list[float] | None] = [None] * len(texts)
    for row in data.get("data", []):
        try:
            vectors[int(row["index"])] = [float(value) for value in row["embedding"]]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RelayResponseError("向量返回内容格式异常") from exc
    if len(vectors) != len(texts) or any(v is None for v in vectors):
        raise RelayResponseError("向量返回数量与请求不一致")
    return vectors  # type: ignore[return-value]
