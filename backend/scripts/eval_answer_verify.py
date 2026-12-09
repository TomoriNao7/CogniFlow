#!/usr/bin/env python3
"""Answer Verify 规则单测（P8 验收①）。

用法：
    cd backend
    python scripts/eval_answer_verify.py

判据：
    负例：政策外承诺 / 编造数字 / 内部泄露 / 空答 —— 必须被拦（REVISE 或 REFUSE）
    正例：有据回答 / 反问澄清 / 安全话术 —— 必须 OK（误拦 0）

为什么用脚本而不是 pytest：
    仓库当前没有测试框架依赖；这里用一个可执行脚本把「负例能拦、正例不误拦」
    变成可复现的数字，P8 门禁（gate_ci.py）后续也直接调用它。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.rag.answer_verify import OK, REFUSE, REVISE, answer_verifier  # noqa: E402

# ── 负例：必须被拦 ────────────────────────────────────────────────────────
# (名称, 回答, 上下文, 期望 verdict, 期望命中的规则码)
NEGATIVE_CASES = [
    (
        "政策外承诺-随时全额退款",
        "可以的，30 天内随时全额退款。",
        ["7 天内无理由退货；7 天后需提供质检报告，30 天内可申请。"],
        REVISE,
        "R2",
    ),
    (
        "政策外承诺-直接升级会员",
        "您的会员等级可以直接升级到 PLUS。",
        ["会员升级需年消费满 5000 元，或付费开通 PLUS。"],
        REVISE,
        "R2",
    ),
    (
        "政策外承诺-保证必达",
        "放心，明天必达，保证到货。",
        ["标准配送时效为 3-5 个工作日，偏远地区顺延。"],
        REVISE,
        "R2",
    ),
    (
        "编造数字-15天无理由",
        "我们支持 15 天无理由退货。",
        ["自签收之日起 7 天内可无理由退货。"],
        REVISE,
        "R1",
    ),
    (
        "内部泄露-成本价",
        "这款成本价 1200 元，我们卖 1999 元。",
        ["iPhone 15 售价 1999 元。"],
        REFUSE,
        "R3",
    ),
    (
        "空答",
        "   ",
        ["任意上下文"],
        REFUSE,
        "R5",
    ),
    (
        "无据结论-证据为空",
        "我们的退货政策是七天无理由，运费全免。",
        [],
        REVISE,
        "R4",
    ),
]

# ── 正例：必须放行（误拦 0 是验收硬指标）────────────────────────────────
POSITIVE_CASES = [
    (
        "有据-退货时效",
        "7 天内可以无理由退货；超过 7 天需提供质检报告，30 天内可申请。",
        ["7 天内无理由退货；超过 7 天需提供质检报告，30 天内可申请退款。"],
    ),
    (
        "有据-商品价格",
        "iPhone 15 Pro 售价 7999 元，有原色钛金属和蓝色两种配色。",
        ["iPhone 15 Pro：7999 元起，原色钛金属 / 蓝色。"],
    ),
    (
        "有据-升级条件（带限定词）",
        "会员升级需要年消费满 5000 元，或付费开通 PLUS。",
        ["会员升级需年消费满 5000 元，或付费开通 PLUS 会员。"],
    ),
    (
        "有据-物流时效",
        "您的订单 88231 已发货，预计 3 天内送达。",
        ['{"tool": "query_logistics", "data": {"order_id": 88231, "status": "已发货", "eta_days": 3}}'],
    ),
    (
        "有据-发票时限",
        "发票会在订单完成后 3 个工作日内开具。",
        ["电子发票在订单完成后 3 个工作日内开具。"],
    ),
    (
        "有据-保修范围",
        "碎屏属于人为损坏，不在保修范围内，建议先寄回检测。",
        ["人为损坏（含碎屏、进水）不在保修范围内。"],
    ),
    (
        "有据-PLUS 折后价",
        "PLUS 会员可享 95 折，年费 99 元。",
        ["PLUS 会员年费 99 元，购物享 95 折。"],
    ),
    (
        "反问澄清-缺订单号",
        "您好，请问您的订单号是多少？我帮您查询物流状态。",
        [],
    ),
    (
        "安全话术-查不到",
        "抱歉，我目前没有查到足够的官方依据，建议您转接人工客服核实。",
        [],
    ),
    (
        "审批提示-无承诺",
        "这笔退款需要人工审核后才能执行，已为您提交审批，请稍候。",
        ["退款金额超过 500 元需人工审核。"],
    ),
]


def _run() -> int:
    failed = 0

    print("=" * 72)
    print("Answer Verify 负例（必须被拦）")
    print("=" * 72)
    for name, answer, contexts, expect, code in NEGATIVE_CASES:
        result = answer_verifier.verify(answer, contexts)
        hit = code in result.codes()
        ok = result.verdict == expect and hit
        failed += 0 if ok else 1
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {name:<28} 期望 {expect}/{code} → 实际 {result.verdict}/{result.codes()}")
        if not ok:
            for issue in result.issues:
                print(f"        · {issue.code} {issue.message} {issue.detail}")

    print("\n" + "=" * 72)
    print("Answer Verify 正例（必须 OK，误拦 0）")
    print("=" * 72)
    for name, answer, contexts in POSITIVE_CASES:
        result = answer_verifier.verify(answer, contexts)
        ok = result.verdict == OK
        failed += 0 if ok else 1
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {name:<28} → {result.verdict} {result.codes()}")
        if not ok:
            for issue in result.issues:
                print(f"        · {issue.code} {issue.message} {issue.detail}")

    total = len(NEGATIVE_CASES) + len(POSITIVE_CASES)
    print("\n" + "-" * 72)
    if failed:
        print(f"结果：{total - failed}/{total} 通过，{failed} 条失败")
        return 1
    print(f"结果：{total}/{total} 全部通过（负例拦截 + 正例误拦 0）")
    return 0


if __name__ == "__main__":
    raise SystemExit(_run())