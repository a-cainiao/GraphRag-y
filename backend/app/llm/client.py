"""LLM 客户端：OpenAI 兼容实现 + Mock 实现。

- chat        普通对话（返回全文）
- chat_stream 流式对话（逐段 yield）
- chat_json   结构化输出（JSON 模式优先；解析失败带错误信息让模型修复，最多 N 次）
- embed       批量向量（统一 L2 归一，余弦 = 点积）

LLM_MOCK=true 时使用 MockLLMClient：
- 向量为字符 bigram 哈希袋（确定性、语义相关：同词块的文本余弦更高）
- chat_json 按领域关键词返回预置抽取结果
"""

import hashlib
import json
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any

import numpy as np

from app.core.config import get_settings
from app.core.logging import get_logger
from app.llm import prompts

logger = get_logger(__name__)


class LLMError(Exception):
    """LLM 调用失败。"""


class ExtractParseError(LLMError):
    """结构化输出解析失败（重试耗尽）。"""


def parse_json_loose(text: str) -> dict:
    """宽松 JSON 解析：去围栏 → 截取最外层大括号 → 去尾逗号。"""
    s = (text or "").strip()
    if not s:
        raise ValueError("空输出")
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z0-9_-]*\s*\n?", "", s)
        s = re.sub(r"\n?\s*```\s*$", "", s)
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j <= i:
        raise ValueError(f"输出中找不到 JSON 对象：{s[:120]!r}")
    s = s[i : j + 1]
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    s = re.sub(r",\s*([}\]])", r"\1", s)
    return json.loads(s)


# ============================================================
# 基类
# ============================================================
class BaseLLMClient(ABC):
    @abstractmethod
    async def chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> str: ...

    @abstractmethod
    def chat_stream(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        temperature: float | None = None,
    ) -> AsyncIterator[str]:
        """流式对话。实现为 async 生成器，调用方 async for 消费。"""
        ...

    async def chat_json(
        self,
        system: str,
        user: str,
        *,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> dict:
        """结构化输出；解析失败时带错误让模型修复，重试耗尽抛 ExtractParseError。"""
        settings = get_settings()
        max_retries = max(settings.llm_max_retries, 1)
        current_user = user
        last_error = ""
        for attempt in range(max_retries):
            raw = ""
            try:
                raw = await self.chat(
                    [{"role": "system", "content": system}, {"role": "user", "content": current_user}],
                    model=model,
                    temperature=temperature,
                    json_mode=True,
                )
                return parse_json_loose(raw)
            except LLMError:
                raise  # 网络/接口错误不做本地修复
            except Exception as exc:  # 解析失败 → 修复重试
                last_error = str(exc)[:300]
                logger.warning("chat_json 第 %d 次解析失败：%s", attempt + 1, last_error)
                current_user = prompts.JSON_REPAIR_USER_TEMPLATE.format(
                    error=last_error, raw=raw[:1500], original_user=user
                )
        raise ExtractParseError(f"JSON 解析失败（重试 {max_retries} 次）：{last_error}")

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[np.ndarray]: ...


# ============================================================
# OpenAI 兼容实现
# ============================================================
class OpenAICompatClient(BaseLLMClient):
    def __init__(self) -> None:
        from openai import AsyncOpenAI

        settings = get_settings()
        self._settings = settings
        self._client = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key or "EMPTY",
            timeout=settings.llm_timeout,
            max_retries=1,  # 应用层自行控制修复重试
        )
        self._json_mode_supported = True

    async def chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> str:
        settings = self._settings
        kwargs: dict[str, Any] = dict(
            model=model or settings.llm_chat_model,
            messages=messages,
            temperature=settings.llm_temperature if temperature is None else temperature,
        )
        if json_mode and self._json_mode_supported:
            kwargs["response_format"] = {"type": "json_object"}
        try:
            resp = await self._client.chat.completions.create(**kwargs)
        except Exception as exc:
            # 部分兼容端点不支持 response_format，降级重试一次
            if json_mode and self._json_mode_supported and "response_format" in str(exc):
                self._json_mode_supported = False
                kwargs.pop("response_format", None)
                resp = await self._client.chat.completions.create(**kwargs)
            else:
                raise LLMError(f"LLM 调用失败：{exc}") from exc
        content = resp.choices[0].message.content
        if content is None:
            raise LLMError("LLM 返回空内容")
        return content

    async def chat_stream(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        temperature: float | None = None,
    ) -> AsyncIterator[str]:
        settings = self._settings
        stream = await self._client.chat.completions.create(
            model=model or settings.llm_chat_model,
            messages=messages,
            temperature=settings.llm_temperature if temperature is None else temperature,
            stream=True,
        )
        async for event in stream:
            delta = event.choices[0].delta.content if event.choices else None
            if delta:
                yield delta

    async def embed(self, texts: list[str]) -> list[np.ndarray]:
        settings = self._settings
        out: list[np.ndarray] = []
        batch = max(settings.ingest_embed_batch, 1)
        for i in range(0, len(texts), batch):
            part = texts[i : i + batch]
            try:
                resp = await self._client.embeddings.create(
                    model=settings.llm_embedding_model, input=part
                )
            except Exception as exc:
                raise LLMError(f"Embedding 调用失败：{exc}") from exc
            order = {d.index: d.embedding for d in resp.data}
            for idx in range(len(part)):
                vec = np.asarray(order[idx], dtype=np.float32)
                norm = float(np.linalg.norm(vec))
                if norm > 0:
                    vec = vec / norm
                out.append(vec)
        return out


# ============================================================
# Mock 实现（LLM_MOCK=true）
# ============================================================
# 领域实体表：名称 -> (类型, 描述, 别名)
_MOCK_ENTITIES: dict[str, tuple[str, str, list[str]]] = {
    "Ame": ("Product", "AI分身社交产品，分身+同城社交+兴趣圈子", []),
    "分身": ("Feature", "用户的AI虚拟形象，能聊天能帮忙", ["AI分身"]),
    "本我分身": ("Feature", "贴合用户本人性格的主分身", ["主分身"]),
    "子分身": ("Feature", "用户创建的专项助手分身", []),
    "官方智能助手": ("Feature", "平台自带的系统助手", []),
    "漫游": ("Feature", "低压力认识附近陌生人的方式", ["漫游模式", "漫游社交"]),
    "兴趣岛": ("Community", "同好聚集的社区，可发帖看动态", ["圈子", "小岛", "兴趣圈子"]),
    "华董汇": ("Community", "Ame平台上的高端资源对接社区", ["华董汇圈子"]),
    "消息": ("Page", "单聊群聊与好友管理模块", []),
    "分身空间": ("Page", "创建和管理分身的页面", []),
    "待办": ("Feature", "提醒与日程记录功能", ["待办提醒"]),
    "测试人格": ("Command", "25道人格测试题指令，提升分身置信度", []),
    "发现同好": ("Command", "推荐附近志趣相投用户的快捷指令", []),
    "逛岛": ("Command", "发现华董汇资源的快捷指令", []),
    "A2A社交": ("Concept", "两个AI分身先互相搭话帮助破冰", []),
    "分身托管": ("Concept", "让分身用用户口吻回复别人的托管对话", []),
    "发布资源": ("Action", "在华董汇发布供需资源帖子", []),
    "点赞": ("Action", "对内容点赞的对外动作，需确认", []),
}

# 固定关系（两实体同时在文本中出现时生成）
_MOCK_RELATIONS: list[tuple[str, str, str, str]] = [
    ("华董汇", "属于平台", "Ame", "华董汇是Ame上的资源对接社区"),
    ("兴趣岛", "属于平台", "Ame", "兴趣岛是Ame的社区功能"),
    ("分身", "属于平台", "Ame", "分身是Ame的核心功能"),
    ("本我分身", "属于平台", "Ame", "本我分身是使用Ame的基础"),
    ("漫游", "属于平台", "Ame", "漫游是Ame的社交方式"),
    ("逛岛", "触发指令", "华董汇", "说逛岛可发现华董汇资源"),
    ("发布资源", "用于", "华董汇", "在华董汇发布资源帖"),
    ("测试人格", "用于", "分身", "提升分身理解用户的置信度"),
]


def _mock_embed_vec(text: str, dim: int) -> np.ndarray:
    """字符 bigram 哈希袋向量：确定性且语义相关（共享词块 → 高余弦）。"""
    vec = np.zeros(dim, dtype=np.float32)
    s = re.sub(r"\s+", "", str(text))
    grams = [s[i : i + 2] for i in range(max(len(s) - 1, 0))] or ([s] if s else [])
    for g in grams:
        digest = hashlib.sha256(g.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        vec[idx] += 1.0
    norm = float(np.linalg.norm(vec))
    if norm == 0:
        vec[hash(s) % dim if s else 0] = 1.0
        norm = 1.0
    return vec / norm


class MockLLMClient(BaseLLMClient):
    def __init__(self) -> None:
        self._dim = get_settings().llm_embedding_dim

    # ---- 对话：从上下文资料块中提炼模板回答 ----
    async def chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> str:
        system = messages[0]["content"] if messages else ""
        last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")

        if "知识图谱抽取引擎" in system:
            return self._extract_json(last_user)
        if "查询实体" in system or "识别提及的知识实体" in system:
            found = [name for name in _MOCK_ENTITIES if name in last_user]
            return json.dumps({"entities": found[:5]}, ensure_ascii=False)
        if "查询改写器" in system:
            # Mock 不做真改写：取历史最后一句 + 当前问拼接不可靠，直接原样返回
            m = re.search(r"【最新问题】(.+)$", last_user, flags=re.S)
            return (m.group(1).strip() if m else last_user).strip()

        # 客服回答：抽取上下文中的 [n] 资料块，给模板化回答
        blocks = re.findall(r"\[(\d+)\]\s*\(([^)]*)\)\n(.+?)(?=\n\[\d+\]|$)", last_user, flags=re.S)
        if not blocks:
            return "知识库中暂时没有这方面的信息。"
        no, _, body = blocks[0]
        body = re.split(r"\n【(?:对话历史|问题)】", body, maxsplit=1)[0].strip()
        answer = re.sub(r"^Q[：:].*?\nA[：:]\s*", "", body, flags=re.S)
        if len(answer) > 480:
            answer = answer[:480].rstrip() + "…"
        return f"{answer} [{no}]\n\n*模拟回答，摘自知识库原文。*"

    async def chat_stream(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        temperature: float | None = None,
    ) -> AsyncIterator[str]:
        text = await self.chat(messages, model=model, temperature=temperature)
        # 按小块流出，模拟打字机
        for i in range(0, len(text), 24):
            yield text[i : i + 24]

    async def embed(self, texts: list[str]) -> list[np.ndarray]:
        return [_mock_embed_vec(t, self._dim) for t in texts]

    # ---- 抽取 ----
    @staticmethod
    def _extract_json(context: str) -> str:
        m = re.search(r"【文本】(.+)$", context, flags=re.S)
        text = m.group(1) if m else context
        entities: list[dict] = []
        seen: set[str] = set()
        for name, (etype, desc, aliases) in _MOCK_ENTITIES.items():
            if name in text and name not in seen:
                seen.add(name)
                entities.append({
                    "name": name,
                    "type": etype,
                    "description": desc,
                    "aliases": [a for a in aliases if a in text],
                })
        relations: list[dict] = []
        for src, rel, tgt, desc in _MOCK_RELATIONS:
            if src in seen and (tgt in seen or tgt == "Ame"):
                relations.append({
                    "source": src, "target": tgt, "type": rel, "description": desc,
                })
        return json.dumps({"entities": entities, "relations": relations}, ensure_ascii=False)


# ============================================================
# 工厂（进程内单例）
# ============================================================
_client: BaseLLMClient | None = None


def get_llm() -> BaseLLMClient:
    global _client
    if _client is None:
        if get_settings().llm_mock:
            _client = MockLLMClient()
        else:
            _client = OpenAICompatClient()
    return _client


def reset_llm() -> None:
    """测试用：重置单例。"""
    global _client
    _client = None
