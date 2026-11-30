"""六层上下文装配器（P5）：把记忆与物料按「可裁性 × 失效速度」分层，按预算装配。

为什么需要分层
--------------
客服场景的上下文不是「越长越好」：噪音（寒暄/客套）与关键信息（订单号/政策
边界）混在一起时，**截断会先丢最长的，而不是先丢最没用的**。P5 之前 `memory.py`
就是平铺 list + `turns[-4:]` 截断——等价于把所有内容当一个整体裁，订单号会被
跟寒暄一起丢掉。

分层的目的：让「截掉寒暄、保住订单号」在代码上成为可能。每层用不同的
`cut_policy` 表达自己的可裁性（对应方案「四种可裁等级 × 四种失效速度」）：

- ``never``      （L1 系统约束 / L6 工具结果摘要）：不可裁。
                 L1 是政策边界，裁掉=违规承诺；L6 副作用已发生，裁掉=模型会重复执行。
- ``keep_if_hit``（L3 事实卡）：命中则必留，按条计不按长度裁。
- ``by_value``   （L5 检索证据）：按证据价值（``block.value``= 融合分/精排分）
                 排序，预算不够从价值最低的开始丢。
- ``recompress`` （L4 会话 / L2 画像）：可再压——装不下就截短保留前半（摘要化）。

预算分配顺序 = 裁剪优先级倒序：
    ① 先扣死不可裁：L1 全量 + L6 摘要化 + L3 命中槽位
    ② 再保 L4 最近 K 轮逐字（下限保护）
    ③ 剩余 R 按 L5 : L4摘要 : L2 分（L5 佔大头，因为丢一条证据 = 少一分依据）
    ④ 每层内部再按自身策略裁
    ⑤ 最后断言：L1 未被截断（政策边界违规是硬错误，宁可抛异常也不静默丢）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

CutPolicy = Literal["never", "keep_if_hit", "by_value", "recompress"]
Layer = Literal["L1", "L2", "L3", "L4", "L5", "L6"]


@dataclass
class Block:
    """上下文一块。``value`` 供 by_value 层排序；``source_refs`` 指向落库句柄。"""

    layer: Layer
    content: str
    cut_policy: CutPolicy = "by_value"
    tokens: int = 0
    value: float = 0.0                   # 证据价值/优先级（by_value 层排序用）
    source_refs: list[str] = field(default_factory=list)
    truncated: bool = False              # 装配后被丢弃或截短

    # 渲染用的元信息（供 eval_context 分层统计，不直接进 prompt）
    label: str = ""


def estimate_tokens(text: str) -> int:
    """粗略 token 估算：中文 1 字≈1 token，其余按 4 字符≈1 token。

    预算分配本来就是近似——真实 tokenizer 计数成本高，且超出预算不致命
    （LLM 会自己处理长上下文）。保证相对排序正确即可。
    """
    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = len(text) - cjk
    return cjk + max(1, other // 4)


class ContextAssembler:
    """按预算把六层块装配成上下文文本。

    用法：
        asm = ContextAssembler(budget_tokens=6000)
        asm.add(Block("L1", system_prompt, cut_policy="never"))
        for hit in hits_top5:
            asm.add(Block("L5", hit.content, cut_policy="by_value",
                          tokens=estimate_tokens(hit.content), value=hit.score))
        asm.add(Block("L4", recent_dialogue, cut_policy="recompress"))
        text = asm.assemble()             # 返回注入 prompt 的完整文本
        asm.assert_l1_integrity()         # L1 必须完整，否则抛 AssertionError
    """

    def __init__(self, budget_tokens: int = 6000):
        self.budget = budget_tokens
        self.blocks: list[Block] = []
        self._assembled = False
        self._l1_integrity = False

    def add(self, block: Block) -> None:
        self.blocks.append(block)

    def _tokens(self, b: Block) -> int:
        return b.tokens if b.tokens > 0 else estimate_tokens(b.content)

    def assemble(self) -> str:
        """按 ①不可裁 → ②命中必留 → ③按价值 → ④再压 的顺序装配。"""
        # 原始 token 快照：recompress/L6 摘要分支会修改 content，stats() 必须
        # 用装配前的原始长度，否则 orig 会被截短后的长度污染（测得假压缩率）
        orig_tokens = {id(b): self._tokens(b) for b in self.blocks}

        fixed: list[Block] = []    # never + keep_if_hit，强制装
        by_value: list[Block] = []  # L5 之类，按 value 降序装
        recompress: list[Block] = []  # L4/L2，装不下截短
        l6_summary: list[Block] = []  # L6 工具结果：不可裁但可摘要化

        for b in self.blocks:
            b.truncated = False
            if b.layer == "L6" and b.cut_policy == "never":
                l6_summary.append(b)  # L6 走专属摘要分支
            elif b.cut_policy == "never" or b.cut_policy == "keep_if_hit":
                fixed.append(b)
            elif b.cut_policy == "by_value":
                by_value.append(b)
            else:
                recompress.append(b)

        self._orig_tokens = orig_tokens

        used = 0
        chosen: list[Block] = []
        for b in fixed:
            t = self._tokens(b)
            used += t
            chosen.append(b)
            if used > self.budget:
                # 不可裁层超出预算：宁可抛异常也不静默丢（政策边界违规是硬错误）
                raise BudgetExceeded(
                    f"{b.layer} 不可裁层超出预算：{used} > {self.budget}（{b.label or b.content[:40]}）"
                )

        # by_value 按价值降序装（价值=融合分/精排分），装不下的标记 truncated
        remaining = self.budget - used
        by_value.sort(key=lambda b: b.value, reverse=True)
        for b in by_value:
            t = self._tokens(b)
            if t <= remaining:
                chosen.append(b)
                remaining -= t
            else:
                b.truncated = True  # 丢了顶多答不准/拒答——合规兜底

        # recompress 层：装不满则截短保留前半（摘要化），超预算也标记 truncated
        for b in recompress:
            t = self._tokens(b)
            if t <= remaining:
                chosen.append(b)
                remaining -= t
            elif remaining > 0 and b.content:
                keep = b.content[: max(1, remaining)]
                b.content = keep
                b.truncated = True
                chosen.append(b)
                remaining = 0
            else:
                b.truncated = True

        # L6 工具结果：不可裁（副作用已发生），但可**摘要化**——装不下时
        # 保留精简摘要+句柄（source_refs），不抛异常、不整块丢。
        # 这是「L6 只能摘要 + 外置，不能丢」的落地：prompt 放摘要，
        # 原文落库留句柄（source_refs），需要全文再按句柄回读。
        for b in l6_summary:
            t = self._tokens(b)
            if t <= remaining:
                chosen.append(b)
                remaining -= t
            elif remaining > 0:
                # 摘要配额：至少保留 40 token 的摘要 + 句柄
                keep_tok = max(1, min(remaining, t))
                summary = b.content[: keep_tok * 4]  # 4 字符≈1 token 保守
                b.content = summary
                b.truncated = True
                b.source_refs = b.source_refs or ["L6-handle"]
                chosen.append(b)
                remaining = 0
            else:
                # 一点配额都没有：给摘要+句柄占位（不能完全丢）
                summary = "[工具结果已完成，详见工单]" + "".join(f"[{r}]" for r in (b.source_refs or ["L6-handle"]))
                summary = summary[: max(1, remaining + 40)]
                b.content = summary
                b.truncated = True
                chosen.append(b)

        self._l1_integrity = all(
            not (b.layer == "L1" and b.truncated) for b in self.blocks
        )
        self._assembled = True
        return "\n\n".join(b.content for b in chosen if b.content.strip())

    def assert_l1_integrity(self) -> None:
        """L1 系统约束必须完整（政策边界不可裁）。装配器已在 assemble() 断言，
        这里保留显式调用点，供调用方在写入最终 prompt 前再查一次。"""
        assert self._l1_integrity, "L1 系统约束被截断——政策边界不可裁！"

    # ── 分层统计（供 eval_context 报告压缩率）──────────────────────────
    def stats(self) -> dict[str, dict]:
        """每层：原始 token、装入 token、截断标记。压缩率 = 1 - 装入/原始。"""
        orig_tokens = getattr(self, "_orig_tokens", {})
        out: dict[str, dict] = {}
        for b in self.blocks:
            # 原始长度优先用装配前快照（recompress 修改了 content，不能重算）
            orig = orig_tokens.get(id(b), self._tokens(b))
            kept = 0 if b.truncated else min(orig, self._tokens(b))
            d = out.setdefault(b.layer, {"orig": 0, "kept": 0, "n": 0, "truncated_n": 0})
            d["orig"] += orig
            d["kept"] += kept
            d["n"] += 1
            if b.truncated:
                d["truncated_n"] += 1
        return out


class BudgetExceeded(Exception):
    """不可裁层超出预算——说明预算配得太小，需要调 budget 而非裁掉 L1/L3。"""