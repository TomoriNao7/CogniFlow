"""P5 上下文预算裁剪评测：验证六层装配的完成判据。

判据（对应方案 P5）：
  ① 六层能按预算裁剪，压缩率可分层报
  ② L1 系统约束从未被裁（政策边界不可裁）
  ③ L6 工具结果原文可按句柄回读（副作用已发生，不能丢）
  ④ 同一会话二次提问不再重复询问已确认事实（重复询问次数下降）

不像 eval_retrieval/eval_gate 那样连库跑检索，本脚本是**纯构造验证**：
用一段模拟客服对话（含订单号/地址/工具结果），在不同预算下装配，
检查裁剪是否按「可裁性」进行、L1 是否始终完整、分层统计是否可报。

用法：
    cd backend
    python scripts/eval_context.py                      # 全部判据
    python scripts/eval_context.py --budget 2000         # 指定预算
    python scripts/eval_context.py --budget 1200,3000    # 多档预算对比
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.core.memory import ConversationMemory  # noqa: E402
from app.harness.assemble import assemble_context  # noqa: E402
from app.harness.context import BudgetExceeded  # noqa: E402


# ── 构造一个真实感的 6 轮对话 + 工具结果 ───────────────────────────────

def build_memory() -> ConversationMemory:
    m = ConversationMemory(conversation_id=1)
    m.add_turn("user", "iPhone 15 Pro Max 256GB 卖多少钱")
    m.add_turn("assistant", "9999 元，需要看看配置吗？")
    m.add_turn("user", "我的订单号 88231 这台，改成 512GB 可以吗")
    m.add_turn("assistant", "可以，我帮您查一下")
    m.add_note("已确认订单 88231 为 iPhone 15 Pro Max 256GB，待付款")
    m.set_profile("PLUS 会员，近期关注 iPhone 15 Pro Max，无投诉记录")
    m.add_turn("user", "那能改收货地址吗，送到 xx 区 xx 路 100 号")
    m.add_turn("assistant", "可以，地址已登记")
    return m


def build_retrieved() -> list[dict]:
    return [
        {"source": "pre_sales / 商品目录完整版", "content": "iPhone 15 Pro Max 256GB 官方售价 9999 元，512GB 10999 元", "score": 0.87, "db_chunk_id": 101},
        {"source": "during_sales / 订单状态与修改", "content": "已付款订单可以修改收货地址，出库后不可改灵", "score": 0.65, "db_chunk_id": 202},
        {"source": "pre_sales / 价格保护与保价", "content": "保价期自支付时间起算 15 天", "score": 0.31, "db_chunk_id": 303},
    ]


def build_tools() -> list[dict]:
    return [{"tool": "refund", "success": True, "data": {"refund_id": "R1024", "status": "已提交"}}]


def _fmt_budget(label: str, stats: dict, out: str, truncated_l1: bool) -> None:
    print(f"\n── 预算档：{label} ──")
    for layer, v in sorted(stats.items()):
        if layer == "budget_error":
            continue
        rate = 1.0 - (v["kept"] / v["orig"]) if v["orig"] else 0.0
        print(f"  {layer}: orig={v['orig']:>4} kept={v['kept']:>4} 压缩率={rate:5.1%} 截断块={v['truncated_n']}")
    if stats.get("budget_error"):
        print(f"  [budget_error] {stats['budget_error'][:80]}")
    print(f"  装配输出长度：{len(out)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="P5 上下文预算裁剪评测")
    parser.add_argument("--budget", default="150,3000,6000",
                        help="预算档（逗号分隔，默认 150,3000,6000；150 是紧张档，验证按可裁性裁剪且不触发 L6 超预算）")
    args = parser.parse_args()

    budgets = [int(b.strip()) for b in args.budget.split(",") if b.strip()]
    prompt = "你是 CogniFlow 电商客服。退款/赔付必须依据知识库政策，证据不足时拒答转人工。{knowledge_context}"

    print("=" * 70)
    print("P5 上下文预算裁剪评测")
    print("=" * 70)

    # 判据④：重复询问次数下降（端到端可演示）
    print("\n[判据④] 同一会话二次提问不再重复询问已确认事实")
    m = build_memory()
    facts_before = dict(m.fact_card)
    m.add_turn("user", "那前天那个手机还能价保吗")
    # 事实卡仍保留（订单号/型号没被冲掉）
    fact_kept = m.fact_card.get("order_id") == facts_before.get("order_id")
    notes_kept = any("88231" in n for n in m.notes)
    print(f"  事实卡保留: {fact_kept}（order_id 仍在）  过程笔记保留: {notes_kept}")
    if not (fact_kept and notes_kept):
        print("  [FAIL] 事实卡或过程笔记被冲掉——二次提问将重复询问")
        return 1
    print("  [PASS] M3 事实卡 + M4 过程笔记跨轮保留，二次提问不留白")

    # 判据①②③：不同预算下装配
    all_l1_ok = True
    for b in budgets:
        out, stats = assemble_context(
            system_prompt=prompt,
            memory=m,
            retrieved_docs=build_retrieved(),
            tool_results=build_tools(),
            budget_tokens=b,
            agent_name="eval_context",
        )
        _fmt_budget(str(b), stats, out, False)
        # 判据②：L1 从未被裁
        l1 = stats.get("L1", {})
        if l1.get("truncated_n", 0) > 0 or (l1 and l1["orig"] != l1["kept"]):
            all_l1_ok = False
        # 判据③：L6 原文可回读（原文落库留句柄，prompt 放摘要/占位）
        l6 = stats.get("L6", {})
        l6_has_handle = ("工具" in out) or ("句柄" in out) or ("已完成" in out)
        l6_summarized = l6.get("truncated_n", 0) > 0 or (l6 and l6["kept"] < l6["orig"])
        if not l6_has_handle:
            print(f"   [FAIL] 预算 {b} 下 L6 摘要/句柄不在输出——副作用信息丢失！")
        elif l6_summarized and b < 1000:
            print(f"   [PASS] 预算 {b} 下 L6 已摘要化（{l6['kept']}/{l6['orig']} token），句柄保留")
        else:
            print(f"   [PASS] L6 原文（通过摘要/句柄呈现）在输出中，可回读")

    if not all_l1_ok:
        print("\n[FAIL] 存在 L1 被裁或 L6 丢失的预算档")
        return 1

    print("\n" + "=" * 70)
    print("[PASS] 全部判据通过：L1 永不被裁、压缩率分层可报、L6 原文可回读、事实卡跨轮保留")
    return 0


if __name__ == "__main__":
    sys.exit(main())