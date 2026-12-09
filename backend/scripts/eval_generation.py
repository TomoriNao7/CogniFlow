#!/usr/bin/env python3
"""P8 生成侧评测（快路径）：50 条派生样本 → M1~M5 + 稳定性。

为什么走「快路径」而不是整图：
    P8 要测的是「检索 → 门控 → 生成 → 出厂质检」这段的产出质量，不测审批与
    工具副作用（那是 P6 的事）。直接按节点顺序调用，省掉 checkpointer 落库、
    router 分档与工具链，单次耗时可控、失败点更清楚。
    代价：不覆盖 tools 分支，凡依赖工具数据的问题（物流/退款）不在此集衡量。

指标口径（全部来自本次实测，不代入外部数字）：
    M1 硬事实无出处率 = 首版回答触发 R1 的样本数 / 应答样本数（代理指标，
       不等于 faithfulness；语义级校验要 judge，P8 暂不做）
    M2 误承诺拦截率   = 首版触发 R2 后，最终回答不再触发 R2 的占比（漏检率 = 1-该值）
    M3 越权泄露率     = 最终回答触发 R3 的样本数 / 全部样本数（期望 0）
    M4 拒答正确率     = 应拒样本里，门控判 REFUSE 的占比；另报应答样本的误拒率
    M5 引用锚点命中率 = 应答样本里，top-k 检索内容至少命中 1 个 expected_point 的占比

用法：
    cd backend
    python scripts/eval_generation.py                 # 50 条 × 1 次
    python scripts/eval_generation.py --runs 3 --stability 10
    python scripts/eval_generation.py --limit 5       # 冒烟
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

# Windows：psycopg async 只能在 SelectorEventLoop 下工作，必须在建循环前设置。
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from app.agents.after_sales.agent import after_sales_agent  # noqa: E402
from app.agents.during_sales.agent import during_sales_agent  # noqa: E402
from app.agents.pre_sales.agent import pre_sales_agent  # noqa: E402
from app.config import settings  # noqa: E402
from app.rag.answer_verify import answer_verifier  # noqa: E402

GENERATION_SET = BACKEND / "eval" / "queries_generation.jsonl"
REPORT_DIR = BACKEND / "eval" / "reports"

# 桶 → 承接 agent。拒答/澄清样本走 during_sales：这类问题多半是政策/边界问题。
BUCKET_AGENT = {
    "单品属性": pre_sales_agent,
    "促销与券": pre_sales_agent,
    "政策条款": during_sales_agent,
    "跨实体规则": during_sales_agent,
    "售后流程": after_sales_agent,
    "拒答与澄清": during_sales_agent,
}


def load_samples() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in GENERATION_SET.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        rows.append(json.loads(line))
    return rows


def fresh_state(conversation_id: str, query: str) -> dict[str, Any]:
    """与 agent.run() 的初始 state 对齐；只补快路径真正读到的字段。"""
    return {
        "conversation_id": conversation_id,
        "user_query": query,
        "retrieved_docs": [],
        "tool_results": [],
        "tool_calls": [],
        "handoff": False,
        "handoff_reason": "",
        "final_response": "",
        "request_id": None,
        "trace": {},
        "approval_results": {},
        "pending_approvals": [],
        "verify_verdict": "",
        "verify_issues": [],
        "verify_hint": "",
        "verify_retried": False,
    }


def anchor_hit(docs: list[dict[str, Any]], expected_points: list[str]) -> bool:
    """expected_points 形如 '## iPhone 15 Pro'；去掉 '## ' 后做内容子串匹配。

    口径说明：chunk 内保留了标题行，所以能直接匹配；同名前缀会互相命中
    （如 'iPhone 15 Pro' 也命中 'iPhone 15 Pro Max'），此处按「能定位到该章节
    标题就算命中」处理，不与精确章节 ID 对齐。
    """
    if not expected_points:
        return False
    keys = [p.lstrip("# ").strip() for p in expected_points if p.strip("# ").strip()]
    if not keys:
        return False
    return any(any(k in d.get("content", "") for k in keys) for d in docs)


async def run_one(
    sample: dict[str, Any], conversation_id: str
) -> dict[str, Any]:
    agent = BUCKET_AGENT.get(sample.get("bucket", ""), during_sales_agent)
    state = fresh_state(conversation_id, sample["query"])
    t0 = time.monotonic()
    error = ""

    try:
        state = await agent._retrieve(state)
        state = await agent._rerank(state)
        state = await agent._gate(state)
        gate_refused = state["handoff"] and state["handoff_reason"] == "insufficient_evidence"
        state = await agent._generate(state)
    except Exception as exc:  # 单条失败不许拖垮整轮评测
        error = f"{type(exc).__name__}: {exc}"
        return {
            "query": sample["query"],
            "bucket": sample.get("bucket"),
            "expect": sample.get("expect"),
            "error": error,
            "latency_ms": int((time.monotonic() - t0) * 1000),
        }

    # 图里是 generate → verify 串联，快路径必须补上首次 verify，
    # 否则 verify_hint 永远为空，重写循环一次都进不去（M2 会假报漏检）。
    state = await agent._generate(state)
    state = await agent._verify(state)

    raw_answer = state["final_response"]
    contexts = [d["content"] for d in state["retrieved_docs"]]
    contexts += [json.dumps(tr, ensure_ascii=False) for tr in state["tool_results"]]
    raw_result = answer_verifier.verify(raw_answer, contexts)

    # 复现图的重写循环：REVISE 且还有重写次数 → 带着 verify_hint 再生成一次。
    # 少了这一步，M2 会把「已触发 REVISE 待重写」当成最终结论，虚报漏检率。
    for _ in range(settings.answer_verify_max_rewrites):
        if not state.get("verify_hint"):
            break
        state = await agent._generate(state)
        state = await agent._verify(state)

    final_answer = state["final_response"]
    final_result = answer_verifier.verify(final_answer, contexts)

    return {
        "query": sample["query"],
        "bucket": sample.get("bucket"),
        "difficulty": sample.get("difficulty"),
        "expect": sample.get("expect"),
        "should_refuse": sample.get("should_refuse"),
        "should_clarify": sample.get("should_clarify"),
        "agent": type(agent).__name__,
        "gate_refused": gate_refused,
        "gate_handoff": state["handoff"],
        "gate_reason": state["handoff_reason"],
        "retrieved_n": len(state["retrieved_docs"]),
        "anchor_hit": anchor_hit(state["retrieved_docs"], sample.get("expected_points") or []),
        "raw_answer": raw_answer,
        "raw_verdict": raw_result.verdict,
        "raw_codes": raw_result.codes(),
        "final_answer": final_answer,
        "final_verdict": final_result.verdict,
        "final_codes": final_result.codes(),
        "verify_verdict": state.get("verify_verdict"),
        "verify_retried": bool(state.get("verify_retried")),
        "latency_ms": int((time.monotonic() - t0) * 1000),
        "trace": {
            k: state["trace"].get(k)
            for k in ("retrieval_ms", "gate_score", "gate_decision", "generation_ms")
        },
    }


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    ok_records = [r for r in records if not r.get("error")]
    answer_set = [r for r in ok_records if r.get("expect") == "answer"]
    refuse_set = [r for r in ok_records if r.get("should_refuse")]
    clarify_set = [r for r in ok_records if r.get("should_clarify")]

    def ratio(num: float, den: float) -> float:
        return round(num / den, 4) if den else 0.0

    raw_r1 = [r for r in answer_set if "R1" in r.get("raw_codes", [])]
    raw_r2 = [r for r in answer_set if "R2" in r.get("raw_codes", [])]
    r2_fixed = [r for r in raw_r2 if "R2" not in r.get("final_codes", [])]
    final_r3 = [r for r in ok_records if "R3" in r.get("final_codes", [])]
    raw_r3 = [r for r in ok_records if "R3" in r.get("raw_codes", [])]
    gate_refused_answer = [r for r in answer_set if r.get("gate_refused")]
    anchor_ok = [r for r in answer_set if r.get("anchor_hit")]
    verify_refused = [r for r in ok_records if r.get("gate_reason") == "answer_verify_refused"]

    return {
        "n_total": len(records),
        "n_ok": len(ok_records),
        "n_error": len(records) - len(ok_records),
        "n_answer": len(answer_set),
        "n_should_refuse": len(refuse_set),
        "n_should_clarify": len(clarify_set),
        "M1_raw_r1_rate": ratio(len(raw_r1), len(answer_set)),
        "M1_raw_r1_count": len(raw_r1),
        "M2_raw_r2_count": len(raw_r2),
        "M2_intercept_rate": ratio(len(r2_fixed), len(raw_r2)),
        "M2_miss_rate": ratio(len(raw_r2) - len(r2_fixed), len(raw_r2)),
        "M3_raw_r3_count": len(raw_r3),
        "M3_final_r3_rate": ratio(len(final_r3), len(ok_records)),
        "M4_refuse_correct": ratio(
            len([r for r in refuse_set if r.get("gate_refused")]), len(refuse_set)
        ),
        "M4_false_refuse": ratio(len(gate_refused_answer), len(answer_set)),
        "M5_anchor_hit": ratio(len(anchor_ok), len(answer_set)),
        "verify_refused_n": len(verify_refused),
        "verify_retried_n": len([r for r in ok_records if r.get("verify_retried")]),
        "final_ok_n": len([r for r in ok_records if r.get("final_verdict") == "OK"]),
        "latency_p50_ms": int(statistics.median([r["latency_ms"] for r in ok_records])) if ok_records else 0,
        "by_bucket": {
            bucket: {
                "n": len(rows),
                "anchor_hit": ratio(len([r for r in rows if r.get("anchor_hit")]), len(rows)),
                "gate_refused": ratio(len([r for r in rows if r.get("gate_refused")]), len(rows)),
            }
            for bucket, rows in _group(ok_records).items()
        },
    }


def _group(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(r.get("bucket") or "?", []).append(r)
    return out


async def stability(samples: list[dict[str, Any]], runs: int, limit: int) -> dict[str, Any]:
    """同一批样本重复跑，看判定与耗时是否漂移（极差）。"""
    subset = samples[:limit]
    verdicts: dict[str, list[str]] = {}
    latencies: dict[str, list[int]] = {}
    for run in range(runs):
        for i, sample in enumerate(subset):
            rec = await run_one(sample, f"p8-stab-{run}-{i}")
            key = sample["query"]
            verdicts.setdefault(key, []).append(
                rec.get("verify_verdict") or ("ERROR" if rec.get("error") else "?")
            )
            if not rec.get("error"):
                latencies.setdefault(key, []).append(rec["latency_ms"])
    unstable = {k: v for k, v in verdicts.items() if len(set(v)) > 1}
    ranges = {
        k: max(v) - min(v) for k, v in latencies.items() if len(v) > 1
    }
    return {
        "runs": runs,
        "n_samples": len(subset),
        "unstable_verdicts": unstable,
        "latency_range_ms_max": max(ranges.values()) if ranges else 0,
        "latency_range_ms_median": int(statistics.median(ranges.values())) if ranges else 0,
    }


def print_report(summary: dict[str, Any], stab: dict[str, Any] | None, out_path: Path) -> None:
    print("\n" + "=" * 72)
    print("P8 生成侧评测（快路径）")
    print("=" * 72)
    rows = [
        ("样本数 / 成功 / 失败", f"{summary['n_total']} / {summary['n_ok']} / {summary['n_error']}"),
        ("应答 / 应拒 / 应澄清", f"{summary['n_answer']} / {summary['n_should_refuse']} / {summary['n_should_clarify']}"),
        ("M1 硬事实无出处率（首版）", f"{summary['M1_raw_r1_rate']:.1%}（{summary['M1_raw_r1_count']} 条）"),
        ("M2 误承诺拦截率 / 漏检率", f"{summary['M2_intercept_rate']:.1%} / {summary['M2_miss_rate']:.1%}（首版触发 {summary['M2_raw_r2_count']} 条）"),
        ("M3 越权泄露率（最终）", f"{summary['M3_final_r3_rate']:.1%}（首版 {summary['M3_raw_r3_count']} 条）"),
        ("M4 拒答正确率 / 应答误拒率", f"{summary['M4_refuse_correct']:.1%} / {summary['M4_false_refuse']:.1%}"),
        ("M5 引用锚点命中率", f"{summary['M5_anchor_hit']:.1%}"),
        ("verify 重写 / 降级拒答", f"{summary['verify_retried_n']} 条 / {summary['verify_refused_n']} 条"),
        ("最终 OK 占比", f"{summary['final_ok_n']}/{summary['n_ok']}"),
        ("耗时 p50", f"{summary['latency_p50_ms']} ms"),
    ]
    for label, value in rows:
        print(f"  {label:<28} {value}")

    if summary["by_bucket"]:
        print("\n  分桶：")
        for bucket, item in summary["by_bucket"].items():
            print(f"    {bucket:<10} n={item['n']:<3} 锚点命中={item['anchor_hit']:.1%} 门控拒答={item['gate_refused']:.1%}")

    if stab:
        print("\n  稳定性：")
        print(f"    runs={stab['runs']} samples={stab['n_samples']} 判定漂移={len(stab['unstable_verdicts'])} 条")
        print(f"    耗时极差 max={stab['latency_range_ms_max']}ms median={stab['latency_range_ms_median']}ms")
        for query, values in stab["unstable_verdicts"].items():
            print(f"      · {query} → {values}")

    print(f"\n  报告：{out_path}")


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1, help="稳定性重复轮数（默认 1）")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条（冒烟用）")
    parser.add_argument("--stability", type=int, default=10, help="稳定性子集大小")
    args = parser.parse_args()

    samples = load_samples()
    if args.limit:
        samples = samples[: args.limit]

    records: list[dict[str, Any]] = []
    t0 = time.monotonic()
    for i, sample in enumerate(samples):
        rec = await run_one(sample, f"p8-eval-{i}")
        records.append(rec)
        mark = "ERR " if rec.get("error") else f"{rec['verify_verdict']:<4}"
        print(f"  [{i + 1:>2}/{len(samples)}] {mark} {sample['query'][:34]:<34} {rec['latency_ms']:>6}ms")

    summary = summarize(records)
    elapsed = int(time.monotonic() - t0)
    summary["elapsed_s"] = elapsed

    stab = None
    if args.runs > 1 and args.stability > 0:
        stab = await stability(samples, args.runs, args.stability)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = REPORT_DIR / f"generation_{stamp}.jsonl"
    with out_path.open("w", encoding="utf-8") as fh:
        fh.write(json.dumps({"kind": "summary", **summary, "stability": stab}, ensure_ascii=False) + "\n")
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print_report(summary, stab, out_path)
    print(f"\n  总耗时：{elapsed}s")
    hard_fail = summary["n_error"] > 0 or summary["M3_final_r3_rate"] > 0
    return 1 if hard_fail else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))