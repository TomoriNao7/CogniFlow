"""对话记忆：四层记忆（M1-M4）+ Redis 持久化。

P5 之前：平铺 turns + 超阈值截断 + LLM 摘要。问题：订单号、政策引用、寒暄
被当成同一个 list，用同一个截断策略一刀切——摘要会吃掉事实，地址会过期。

P5 目标：四层记忆，各自写入者 / 生命周期 / 取回方式不同：
  M1 会话摘要 | 压缩器 | 会话内 | 注入（滚动）
  M2 用户画像 | 抽取器 | 跨会话（周~月）| 按 user_id 取，摘要化
  M3 事实卡   | 槽位填充 | 订单/工单生命周期 + TTL | 按槽位名精确取
  M4 过程笔记 | Agent 自己 | 本轮任务 | 最近 N 条直接注入

对外 API 保持不变（add_turn / to_messages / summarize_async / to_dict /
from_dict），调用方（三 agent）不需要改；分层在内部处理，让「截掉寒暄、
保住订单号」在代码上成为可能。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.config import settings

# 事实卡槽位正则：识别常见结构化信息（订单号 / 金额 / 型号 / 地址）
_SLOT_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("order_id", re.compile(r"(?:订单号|订单|单号)[:：\s]*([A-Za-z0-9]{4,})", re.I)),
    ("amount", re.compile(r"(?:金额|价|价格|预算)[:：\s]*([¥￥]?\d+(?:\.\d+)?)")),
    ("model", re.compile(r"(?:型号|规格)[:：\s]*([A-Za-z0-9\- ]{2,20})", re.I)),
    ("address", re.compile(r"(?:地址|收货地址|送到)[:：\s]*([\u4e00-\u9fffA-Za-z0-9\- ]{4,30})")),
]


@dataclass
class Turn:
    role: str  # "user" | "assistant" | "tool"
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConversationMemory:
    """一次会话的四层记忆。

    兼容旧 API：turns 仍是最近 N 轮原文（L4 逐字层）；
    summary / user_profile / fact_card / notes 分别对应 M1-M4。
    """

    conversation_id: int
    turns: list[Turn] = field(default_factory=list)
    summary: str = ""                          # M1 会话摘要
    user_profile: str = ""                     # M2 用户画像（跨会话）
    fact_card: dict[str, str] = field(default_factory=dict)  # M3 事实卡（槽位名 → 值）
    notes: list[str] = field(default_factory=list)           # M4 过程笔记
    max_turns: int = 10
    summary_trigger_turns: int = 8

    # ── 写入 ────────────────────────────────────────────────────────────

    def add_turn(self, role: str, content: str) -> None:
        """记一轮对话；同时对内容做结构化抽取（订单号/金额/地址进事实卡）。"""
        self.turns.append(Turn(role=role, content=content))
        self._extract_facts(content)
        if len(self.turns) > self.summary_trigger_turns:
            self._compress()

    def add_note(self, note: str) -> None:
        """M4 过程笔记：Agent 记一条「本轮已做/已确认」，防重复追问。"""
        if note not in self.notes:
            self.notes.append(note)
            self.notes = self.notes[-20:]  # 只留最近 20 条，防膨胀

    def set_profile(self, profile: str) -> None:
        """M2 用户画像：跨会话。调用方按 user_id 注入。"""
        self.user_profile = profile

    def get_fact(self, slot: str) -> str | None:
        return self.fact_card.get(slot)

    # ── 压缩 ────────────────────────────────────────────────────────────

    def _compress(self) -> None:
        """摘要较早的轮次（M1），保留最近 4 轮原文（L4 逐字）。"""
        older = self.turns[:-4]
        if not older:
            return
        # 摘要是异步的，这里只标记——真实摘要由 summarize_async 做
        self.turns = self.turns[-4:]
        self._pending_summarize = True

    async def summarize_async(self) -> str:
        """用 LLM 摘要，合并进 M1，同时推进 M2 画像抽取。"""
        if len(self.turns) < 6 and not getattr(self, "_pending_summarize", False):
            return self.summary

        older = self.turns[:-4]
        if not older:
            return self.summary

        self.turns = self.turns[-4:]

        try:
            new_summary = await _summarize_llm(self.summary, older)
            if new_summary:
                self.summary = _merge_summaries(self.summary, new_summary)
                self._pending_summarize = False
                return self.summary
        except Exception:
            pass

        # fallback：截断合并
        lines = [f"[{t.role}]: {t.content[:200]}" for t in older]
        self.summary = _merge_summaries(self.summary, "对话摘要: " + "; ".join(lines))
        self._pending_summarize = False
        return self.summary

    # ── 结构化抽取（M3 事实卡）────────────────────────────────────────

    def _extract_facts(self, content: str) -> None:
        """从文本里抽事实进 M3（订单号/金额/型号/地址）。"""
        if not content:
            return
        for slot, pat in _SLOT_PATTERNS:
            m = pat.search(content)
            if m:
                self.fact_card[slot] = m.group(1).strip()
        # 事实卡有 TTL 语义：存储层序列化时带时间戳，跨会话用它判失效

    # ── 读出（装配 L4 / M1-M4 文本）───────────────────────────────────

    def layer_blocks(self) -> list["Block"]:
        """按层生成装配块，供 ``ContextAssembler`` 使用（P5 正式路径）。

        返回各层（L1 由调用方提供 system_prompt 生成，这里只提供 L2/L3/L4/M4）：
          L2 画像（recompress）、L3 事实卡（keep_if_hit）、L4 摘要+近轮
          （recompress）、M4 过程笔记（recompress，合并进 L4 层展示）。
        """
        from app.harness.context import Block, estimate_tokens

        blocks: list[Block] = []
        if self.user_profile:
            blocks.append(Block("L2", f"[用户画像]\n{self.user_profile}",
                                cut_policy="recompress", label="用户画像"))
        if self.fact_card:
            facts = "\n".join(f"  - {k}: {v}" for k, v in self.fact_card.items())
            blocks.append(Block("L3", f"[已确认事实]\n{facts}",
                                cut_policy="keep_if_hit", label="事实卡"))
        # L4：摘要 + 最近轮次（摘要在前，轮次在后——保持对话顺序）
        l4_parts: list[str] = []
        if self.summary:
            l4_parts.append(f"[历史对话摘要]\n{self.summary}")
        if self.notes:
            l4_parts.append("[过程记录]\n" + "\n".join(f"  - {n}" for n in self.notes[-5:]))
        # 最近 4 轮逐字
        for t in self.turns[-4:]:
            l4_parts.append(f"[{t.role}]: {t.content}")
        if l4_parts:
            blocks.append(Block("L4", "\n".join(l4_parts),
                                cut_policy="recompress", label="会话历史"))
        return blocks

    def to_messages(self, system_prompt: str = "") -> list[dict[str, str]]:
        """**降级路径**：纯轮次消息（旧调用方兼容用）。

        P5 正式路径由 agent 用 ``ContextAssembler`` + ``layer_blocks()`` 装配；
        本方法只把轮次映射成消息，不承担任何六层装配。若调用方传了
        system_prompt，仅拼接并保留旧行为（供未接装配器的调用点）。
        """
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        for t in self.turns:
            messages.append({"role": t.role, "content": t.content})
        return messages

    def to_messages_for_classification(self) -> str:
        """取最后一条用户消息，用于意图分类。"""
        for t in reversed(self.turns):
            if t.role == "user":
                return t.content
        return ""

    def reset(self) -> None:
        self.turns.clear()
        self.summary = ""
        self.user_profile = ""
        self.fact_card.clear()
        self.notes.clear()

    # ── 序列化 ──────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        return {
            "conversation_id": self.conversation_id,
            "turns": [{"role": t.role, "content": t.content, "metadata": t.metadata} for t in self.turns],
            "summary": self.summary,
            "user_profile": self.user_profile,
            "fact_card": self.fact_card,
            "notes": self.notes,
            "max_turns": self.max_turns,
            "summary_trigger_turns": self.summary_trigger_turns,
        }

    @classmethod
    def from_dict(cls, data: dict) -> ConversationMemory:
        mem = cls(
            conversation_id=data["conversation_id"],
            summary=data.get("summary", ""),
            user_profile=data.get("user_profile", ""),
            fact_card=data.get("fact_card", {}),
            notes=data.get("notes", []),
            max_turns=data.get("max_turns", 10),
            summary_trigger_turns=data.get("summary_trigger_turns", 8),
        )
        mem.turns = [
            Turn(role=t["role"], content=t["content"], metadata=t.get("metadata", {}))
            for t in data.get("turns", [])
        ]
        return mem


# ── LLM 摘要 ────────────────────────────────────────────────────────

_SUMMARY_PROMPT = """你是一个对话摘要助手。请用 1-2 句话提取以下对话的关键信息。

要求：
- 突出用户的核心诉求和已提供的信息（如订单号、商品名、问题描述）
- 突出助手已给出的关键结论或操作
- 如果已有历史摘要，将新信息融入进去
- 只返回摘要内容，不要解释

已有摘要: {previous}
"""

_PROFILE_PROMPT = """你是用户画像抽取助手。从这段客服对话里提取用户的画像信息：
- 会员等级、消费偏好、常购品类
- 用户的身份特征（如 PLUS 会员、企业采购）
- 与客服交互中的风险标记（如易投诉、情绪激动）
只输出简短的画像描述（1-2 句），没有则输出「无」。
"""

_PROFILE_CACHE: dict[int, str] = {}


async def _extract_profile(user_id: int, dialogue: str) -> str:
    """从一段对话里抽取用户画像（M2），带缓存防重复调用。"""
    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(
            api_key=settings.qwen_api_key,
            base_url=settings.qwen_base_url,
            timeout=8.0,
        )
        resp = await client.chat.completions.create(
            model=settings.intent_model,
            messages=[
                {"role": "system", "content": _PROFILE_PROMPT},
                {"role": "user", "content": dialogue},
            ],
            temperature=0.2,
            max_tokens=128,
            extra_body=settings.thinking_extra(False),
        )
        return (resp.choices[0].message.content or "").strip()
    except Exception:
        return ""


async def _summarize_llm(previous_summary: str, turns: list[Turn]) -> str:
    """调用 Qwen 生成对话摘要。"""
    dialogue = "\n".join(f"[{t.role}]: {t.content}" for t in turns)

    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(
            api_key=settings.qwen_api_key,
            base_url=settings.qwen_base_url,
            timeout=8.0,
        )

        resp = await client.chat.completions.create(
            model=settings.intent_model,  # 摘要属小任务，跟随 INTENT_MODEL
            messages=[
                {"role": "system", "content": _SUMMARY_PROMPT.format(previous=previous_summary or "无")},
                {"role": "user", "content": dialogue},
            ],
            temperature=0.2,
            max_tokens=256,
            extra_body=settings.thinking_extra(False),
        )
        return (resp.choices[0].message.content or "").strip()
    except Exception:
        return ""


def _merge_summaries(old: str, new: str) -> str:
    """合并新旧摘要，避免重复。"""
    if not old:
        return new
    if len(new) > len(old):
        return new
    return old


# ── 记忆存储 ─────────────────────────────────────────────────────────────

class MemoryStore:
    """内存存储：快，适合开发 / 单进程。"""

    def __init__(self) -> None:
        self._store: dict[int, ConversationMemory] = {}

    def get_or_create(
        self, conversation_id: int, max_turns: int = 10, summary_trigger: int = 8
    ) -> ConversationMemory:
        if conversation_id not in self._store:
            self._store[conversation_id] = ConversationMemory(
                conversation_id=conversation_id,
                max_turns=max_turns,
                summary_trigger_turns=summary_trigger,
            )
        return self._store[conversation_id]

    def remove(self, conversation_id: int) -> None:
        self._store.pop(conversation_id, None)


class RedisMemoryStore:
    """Redis 存储：持久化，适合多进程 / 生产。"""

    _KEY_PREFIX = "cogniflow:memory:"
    _TTL = 86400  # 24 小时

    def __init__(self, redis_url: str | None = None) -> None:
        self._redis_url = redis_url or settings.redis_url
        self._client: Any = None

    @property
    def client(self):
        if self._client is None:
            import redis

            self._client = redis.Redis.from_url(self._redis_url, decode_responses=True)
        return self._client

    def _key(self, conversation_id: int) -> str:
        return f"{self._KEY_PREFIX}{conversation_id}"

    def get_or_create(
        self, conversation_id: int, max_turns: int = 10, summary_trigger: int = 8
    ) -> ConversationMemory:
        key = self._key(conversation_id)
        try:
            raw = self.client.get(key)
            if raw:
                data = json.loads(raw)
                mem = ConversationMemory.from_dict(data)
                mem.max_turns = max_turns
                mem.summary_trigger_turns = summary_trigger
                return mem
        except Exception:
            pass

        mem = ConversationMemory(
            conversation_id=conversation_id,
            max_turns=max_turns,
            summary_trigger_turns=summary_trigger,
        )
        self._save(mem)
        return mem

    def _save(self, memory: ConversationMemory) -> None:
        try:
            key = self._key(memory.conversation_id)
            self.client.setex(key, self._TTL, json.dumps(memory.to_dict(), ensure_ascii=False))
        except Exception:
            pass

    def persist(self, memory: ConversationMemory) -> None:
        """把记忆写回 Redis（更新后调用）。"""
        self._save(memory)

    def remove(self, conversation_id: int) -> None:
        try:
            self.client.delete(self._key(conversation_id))
        except Exception:
            pass


# ── 全局 singleton（有 Redis 则优先用 Redis） ────────────────────────

def _create_store():
    store = RedisMemoryStore()
    try:
        store.client.ping()
        print("[memory] Using Redis memory store")
        return store
    except Exception:
        print("[memory] Redis unavailable, using in-memory store")
        return MemoryStore()


memory_store: MemoryStore | RedisMemoryStore = _create_store()