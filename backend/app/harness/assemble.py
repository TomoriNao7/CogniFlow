"""共享的六层上下文装配辅助（P5）：三 agent 的 _generate 共用同一装配逻辑。

把「L1 系统约束 + L2 画像 + L3 事实卡 + L4 会话 + L5 证据 + L6 工具结果」
的装配收拢到这里，三 agent 各调一次，避免每处复制一份六层判据——装配逻辑
改一处，三处生效。这也是方案「六层装配与生成解耦」的本意。
"""

from __future__ import annotations

import json

from app.core.memory import ConversationMemory
from app.harness.context import Block, BudgetExceeded, ContextAssembler, estimate_tokens


def assemble_context(
    *,
    system_prompt: str,
    memory: ConversationMemory,
    retrieved_docs: list[dict],
    tool_results: list[dict],
    budget_tokens: int,
    agent_name: str = "",
) -> tuple[str, dict]:
    """装配六层上下文，返回 (装配后文本, 分层统计)。

    参数全部显式传入，不依赖 AgentState 的具体结构，三 agent 复用同一逻辑。
    """
    # L1 系统约束：去掉旧 prompt 的 {knowledge_context} 占位符（证据在 L5）
    l1 = system_prompt.replace("{knowledge_context}", "").strip()

    asm = ContextAssembler(budget_tokens=budget_tokens)
    asm.add(Block("L1", l1, cut_policy="never", label="系统约束"))

    # L2 画像 + L3 事实卡 + L4 会话记忆（来自 memory 的 layer_blocks）
    for b in memory.layer_blocks():
        asm.add(b)

    # L5 检索证据：按融合分（score）作为证据价值，超预算从低分丢弃
    for d in retrieved_docs:
        asm.add(Block(
            "L5", f"[{d.get('source', '')}] {d['content']}",
            cut_policy="by_value",
            tokens=estimate_tokens(d["content"]),
            value=float(d.get("score", 0.0)),
            source_refs=[str(d.get("db_chunk_id", ""))],
        ))

    # L6 工具结果：副作用已发生，不可裁（摘要化后整体保留）
    tool_lines = []
    for tr in tool_results:
        if tr.get("success"):
            data_str = json.dumps(tr.get("data", {}), ensure_ascii=False)
            tool_lines.append(f"### {tr['tool']}\n{data_str[:500]}")
    if tool_lines:
        asm.add(Block("L6", "[工具执行结果]\n" + "\n".join(tool_lines),
                      cut_policy="never", label="工具结果"))

    try:
        assembled = asm.assemble()
        asm.assert_l1_integrity()
        budget_error = ""
    except BudgetExceeded as exc:
        # 理论上不应发生（L1 是 prompt，预算 6000 足够）；兜底保留 L1 + 证据
        budget_error = str(exc)
        evidence = "\n---\n".join(
            f"[{d.get('source', '')}] {d['content']}" for d in retrieved_docs[:3]
        )
        assembled = system_prompt.replace(
            "{knowledge_context}", evidence or "暂无匹配知识"
        )

    return assembled, {"budget_error": budget_error, **asm.stats()}


def fallback_tool_context(tool_results: list[dict]) -> str:
    """兜底路径：工具结果以纯文本进 system（仅在预算异常时用）。"""
    out = "\n\n## 工具查询结果\n"
    for tr in tool_results:
        data_str = json.dumps(tr.get("data", {}), ensure_ascii=False, indent=2)
        out += f"\n### {tr['tool']}\n{data_str}\n"
    return out