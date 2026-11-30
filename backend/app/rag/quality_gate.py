"""证据门控（Quality Gate）：客服场景「证据不足仍强行作答」的合规拦截层。

为什么需要它
------------
客服场景里「无依据即承诺赔付」「证据不足仍强行作答」是**合规问题**，不是体验
优化。检索层给出的是「最像的若干 chunk」，但它不会判断这些证据到底够不够支撑
一个负责任的回答。门控负责在**证据进入生成之前**做一次判定，避免模型在证据
不足时编造答案。

三态判定
--------
- ``PROCEED``：证据充分，直接进入工具决策与生成。
- ``REWRITE``：证据边界模糊，用**零 LLM 的确定性改写**重检索一次再判。
  不调用 LLM 是因为 C-3 Query Rewrite 实验已全量否决 LLM 改写（额外 P95
  2024ms，超判据 7 倍），确定性改写成本 < 10ms。
- ``REFUSE``：证据为空或明显不足，直接拒答并转人工。

判据
----
1. **融合分数**：``retriever._fusion`` 的加权融合分（``0.1*BM25 + 0.9*余弦
   相似度``），代表「证据强度」。注意 ``rerank_mode`` 默认 ``off``，因此这里
   用的是融合分而不是精排分。
2. **关键实体覆盖率**：从 query 抽出的实体，有多少出现在 top-k 证据文本里。
   证据里没有对上用户问的那个实体，即使分数再高也不能放行。

阈值不拍脑袋：由 ``backend/scripts/eval_gate.py`` 在「应拒样本 + 有答案样本」
的分数分布上校准，取能分开两个分布的分界。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.config import settings

# ── 三态常量 ──────────────────────────────────────────────────────────────

PROCEED = "proceed"
REWRITE = "rewrite"
REFUSE = "refuse"

# ── 实体抽取的停用词与品类词表 ───────────────────────────────────────────

# 英文停用词：产品词里常见的泛称，不承载「问的是哪个实体」的信息
_EN_STOPWORDS = frozenset(
    {
        "pro", "max", "plus", "air", "mini", "ultra", "se", "lite", "pro max",
        "gb", "tb", "mb", "usb", "type", "the", "and", "for", "with",
    }
)

# 中文品类词表：只有这些词作为「实体」参与覆盖率判定。
# 为什么不能拿所有中文片段当实体：属性词（续航、颜色、退货…）在证据里未必
# 原样出现，把它们算进来会把覆盖率永久拉低，PROCEED 永远进不了。
_ZH_ENTITY_TERMS = (
    "手机", "平板", "耳机", "电视", "冰箱", "洗衣机", "空调", "显示器", "键盘",
    "鼠标", "手表", "扫地机器人", "空气净化器", "游戏机", "显卡", "笔记本",
    "电脑", "充电器", "音箱", "摄像头", "路由器", "电饭煲", "微波炉", "烤箱",
    "吸尘器", "吹风机", "剃须刀", "电动牙刷", "门锁", "灯具", "沙发", "餐桌",
)

# 拉丁 token：型号、品牌、系列名等（iPhone 15 Pro → iPhone / Pro / 15）
_LATIN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*")

# 全角标点 → 半角，便于改写时归一化
_FULLWIDTH_MAP = {ord(c): ord(c) - 0xFEE0 for c in "，。！？：；（）［］【】"}


@dataclass
class GateDecision:
    """门控判定结果，同时用于落库与 trace 回放。"""

    decision: str                      # PROCEED / REWRITE / REFUSE
    reason: str                        # 人类可读的判定理由
    top_score: float                   # 融合分最高的那条证据分数
    entity_coverage: float             # 关键实体覆盖率，0~1
    entity_hit: list[str] = field(default_factory=list)    # 命中的实体
    entity_miss: list[str] = field(default_factory=list)   # 未命中的实体

    def to_dict(self) -> dict:
        return {
            "decision": self.decision,
            "reason": self.reason,
            "top_score": self.top_score,
            "entity_coverage": self.entity_coverage,
            "entity_hit": list(self.entity_hit),
            "entity_miss": list(self.entity_miss),
        }


class QualityGate:
    """证据门控。

    纯函数式判定：输入 query 与检索结果，输出三态判定，**不调用 LLM、不访问
    数据库**，因此可以单独测试，也可以在任意 Agent 里复用。
    """

    def __init__(
        self,
        proceed_threshold: float | None = None,
        refuse_threshold: float | None = None,
        entity_coverage_min: float | None = None,
        enabled: bool | None = None,
    ) -> None:
        # 阈值优先取显式传入，否则读配置；配置尚未添加时用兜底默认值，
        # 保证本模块在 P4-2 之前也能独立编译与测试。
        if proceed_threshold is None:
            proceed_threshold = float(
                getattr(settings, "gate_proceed_threshold", 0.55)
            )
        if refuse_threshold is None:
            refuse_threshold = float(getattr(settings, "gate_refuse_threshold", 0.30))
        if entity_coverage_min is None:
            entity_coverage_min = float(
                getattr(settings, "gate_entity_coverage_min", 0.60)
            )
        if enabled is None:
            enabled = bool(getattr(settings, "gate_enabled", True))

        self.proceed_threshold = proceed_threshold
        self.refuse_threshold = refuse_threshold
        self.entity_coverage_min = entity_coverage_min
        self.enabled = enabled

    # ── 主判定 ────────────────────────────────────────────────────────────

    def decide(self, query: str, hits: list[dict]) -> GateDecision:
        """对一条 query 及其检索结果做三态判定。

        ``hits`` 为 Agent 检索后写入的字典列表，每条需含 ``content``（证据原文）
        与 ``score``（融合分）。结构与 ``AgentState["retrieved_docs"]`` 一致。
        """
        if not self.enabled:
            # 门控关闭时直接放行，保留降级能力
            return GateDecision(
                decision=PROCEED,
                reason="门控已关闭，直接放行",
                top_score=_top_score(hits),
                entity_coverage=1.0,
            )

        query = (query or "").strip()
        top_score = _top_score(hits)
        coverage, hit, miss = self._coverage(query, hits)

        # 1) 证据为空：无论分数如何都拒
        if not hits:
            return GateDecision(
                decision=REFUSE,
                reason="检索结果为空，无任何证据支撑",
                top_score=top_score,
                entity_coverage=coverage,
                entity_hit=hit,
                entity_miss=miss,
            )

        # 2) 分数足够高且实体覆盖达标：放行
        if top_score >= self.proceed_threshold and coverage >= self.entity_coverage_min:
            return GateDecision(
                decision=PROCEED,
                reason=(
                    f"融合分 {top_score:.4f} ≥ {self.proceed_threshold:.2f}，"
                    f"实体覆盖 {coverage:.0%} 达标"
                ),
                top_score=top_score,
                entity_coverage=coverage,
                entity_hit=hit,
                entity_miss=miss,
            )

        # 3) 分数明显偏低且实体几乎没对上：拒答
        if top_score <= self.refuse_threshold and coverage <= 0.5:
            return GateDecision(
                decision=REFUSE,
                reason=(
                    f"融合分 {top_score:.4f} ≤ {self.refuse_threshold:.2f}，"
                    f"实体覆盖 {coverage:.0%}，证据不足"
                ),
                top_score=top_score,
                entity_coverage=coverage,
                entity_hit=hit,
                entity_miss=miss,
            )

        # 4) 其余情况：证据边界模糊，确定性改写后重检索再判
        return GateDecision(
            decision=REWRITE,
            reason=(
                f"融合分 {top_score:.4f} 处于阈值区间，"
                f"实体覆盖 {coverage:.0%}，尝试确定性改写重检索"
            ),
            top_score=top_score,
            entity_coverage=coverage,
            entity_hit=hit,
            entity_miss=miss,
        )

    # ── 确定性改写（零 LLM） ───────────────────────────────────────────────

    def rewrite(self, query: str) -> str:
        """零 LLM 的确定性改写：全角归一化 + 标点清理 + 同义词扩展。

        只做机械变换，不改变用户意图，成本远低于 LLM 改写。C-3 已否决 LLM
        改写（P95 超判据 7 倍），此处不再走那条路。
        """
        text = (query or "").translate(_FULLWIDTH_MAP)
        # 全角已归一为半角，这里把半角与中文标点一并清理成空格
        text = re.sub(r"[,.!?:;()\"'[\]{}<>、，。！？：；（）“”‘’\s]+", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        # 同义词扩展：把常见口语叫法映射到知识库惯用词，提高实体对齐率
        for nick, formal in _ALIAS_MAP.items():
            if nick in text:
                text = text.replace(nick, formal)
        return text

    # ── 实体覆盖 ──────────────────────────────────────────────────────────

    def _coverage(self, query: str, hits: list[dict]) -> tuple[float, list[str], list[str]]:
        """抽取 query 实体，统计在证据文本中的命中比例。

        抽不到实体时（如纯功能词问句）覆盖率记为 1.0，避免用「没实体」惩罚
        本就不需要实体的问句——此时交给分数判据决定。
        """
        entities = self._extract_entities(query)
        if not entities:
            return 1.0, [], []

        evidence = "\n".join(
            str(h.get("content", "")) for h in hits
        ).lower()

        hit: list[str] = []
        miss: list[str] = []
        for ent in entities:
            if ent.lower() in evidence:
                hit.append(ent)
            else:
                miss.append(ent)

        return len(hit) / len(entities), hit, miss

    def _extract_entities(self, query: str) -> list[str]:
        """从 query 里抽「硬实体」：字母+数字组合的型号串 + 中文品类词。

        只保留这两类作为覆盖率判据：
        1. 型号串（K8 / S24 / 15 Pro 的 K8、S24 这类「字母开头且含数字」的词）——
           它承载「问的是哪一款」，证据里必须出现；
        2. 中文品类词（手机 / 耳机 / 笔记本…），问类目规则时承载「问的是哪类商品」。

        刻意剔除三类「非硬实体」，否则覆盖率判据会误杀：
        - 纯数字（15 / 16 / 88231）：「iPhone 16」把 16 当实体，会被证据里
          iPhone 15 的「15」字面命中，造成「假覆盖」漏放；孤立数字只是场景设定。
        - 纯品牌词（iphone / airpods / sony）：知识库文档用「手机 / 耳机 /
          数码」等品类词指代是常态，实测两条高相关证据因此被误拒。
          品牌信息由「字母+数字」组合串（15 Pro → 拆不出则交给分数判据）承载。
        - 英文停用词（pro / max / plus / gb…）与单字母。
        """
        entities: list[str] = []

        for tok in _LATIN_RE.findall(query or ""):
            low = tok.lower()
            if low in _EN_STOPWORDS or len(low) < 2:
                continue
            if tok[0].isdigit():
                # 纯数字 token：不是型号，不承载「必须出现」的判据
                continue
            if not any(ch.isdigit() for ch in tok):
                # 纯字母品牌词：被品类词指代是常态，不作为硬实体
                continue
            entities.append(tok)

        # 中文品类词：只取词表里的词，不把整段中文当实体
        for term in _ZH_ENTITY_TERMS:
            if term in (query or ""):
                entities.append(term)

        # 去重并保持出现顺序
        seen: set[str] = set()
        result: list[str] = []
        for ent in entities:
            key = ent.lower()
            if key not in seen:
                seen.add(key)
                result.append(ent)
        return result


# 同义词映射：口语叫法 → 知识库惯用词（确定性改写用）
_ALIAS_MAP = {
    "苹果": "iPhone",
    "苹果手机": "iPhone",
    "苹果平板": "iPad",
    "无线耳机": "AirPods",
    "蓝牙耳机": "耳机",
}


def _top_score(hits: list[dict]) -> float:
    """取检索结果里最高的融合分。"""
    if not hits:
        return 0.0
    best = 0.0
    for h in hits:
        try:
            s = float(h.get("score", 0.0))
        except (TypeError, ValueError):
            continue
        if s > best:
            best = s
    return best
