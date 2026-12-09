"""P4 证据门控评测：拒答率 / 误拒率 / 改写触发率 / 阈值校准。

为什么单独一个脚本
------------------
门控的指标不是 Hit@k。检索指标衡量「排得准不准」，门控衡量「该不该答」，
两者方向相反：

- **拒答率**（应拒样本里真的被拒的比例）：漏放一条 = 一次无依据承诺，合规事故。
- **误拒率**（有答案样本里被误拒的比例）：误拒一条 = 一次可用性事故，
  用户问了个能答的问题却被挡回去。

这两个指标此消彼长，所以阈值不能拍脑袋写死。本脚本在「应拒分布」与「有答案
分布」的交叉区上扫描阈值，把「能分开两个分布的分界」找出来，并把选定阈值的
生产口径原样报出来（含确定性改写重检索）。

口径
----
- 应拒样本：``backend/eval/queries_no_answer.jsonl`` 9 条（refuse 7 / clarify 2）
  （原 10 条中「升 PLUS」在 P8 已修正为 answer：语料含会员升级条件，
  不再是无答案样本，从应拒口径剔除，行保留在文件里作留档。）
- 有答案样本：``backend/eval/queries.jsonl`` 83 条（这里只关心「不该被拒」）
- ``clarify`` 与 ``refuse`` 同归「不该放行」一类：门控没有单独的澄清态，
  澄清动作由 Agent 的 handoff 承担。
- 检索路径与线上一致（BM25 bigram + 向量 + 加权融合，权重 0.1/0.9），
  因此门控看到的融合分就是线上看到的那一个。

用法
----
    python backend/scripts/eval_gate.py                  # 用当前配置阈值评测
    python backend/scripts/eval_gate.py --sweep          # 额外跑阈值扫描
    python backend/scripts/eval_gate.py --sweep --json out.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR / "scripts"))

import eval_retrieval as er  # noqa: E402  复用已验证与线上对齐的检索实现

from app.rag.ingestion import BM25_INDEX_PATH  # BM25 索引路径（eval_retrieval 里是函数内局部导入）
from app.rag.quality_gate import PROCEED, REFUSE, REWRITE, GateDecision, QualityGate  # noqa: E402

NO_ANSWER_PATH = er.EVAL_DIR / "queries_no_answer.jsonl"


# ── 数据加载 ───────────────────────────────────────────────────────────────────


def load_no_answer() -> list[dict]:
    """读取应拒样本集，字段 query / expect / why / near_doc。"""
    if not NO_ANSWER_PATH.exists():
        sys.exit(f"应拒集不存在：{NO_ANSWER_PATH}")
    items: list[dict] = []
    with open(NO_ANSWER_PATH, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            q = json.loads(line)
            assert q.get("query"), f"第 {i} 行缺 query"
            assert q.get("expect") in ("refuse", "clarify", "answer"), f"第 {i} 行 expect 非法"
            # P8 修正：该问句语料里已有答案（会员升级条件），不再是无答案样本，
            # 从应拒集剔除，只留 refuse/clarify 参与拒答率口径；行保留在文件里作留档。
            if q.get("expect") == "answer":
                continue
            items.append(q)
    return items


# ── 检索（与线上同一条路径） ───────────────────────────────────────────────────


# 命中缓存：第一轮与改写后的命中只与问句有关，与阈值无关。扫描要跑几十组阈值，
# 若每组都重跑检索，向量检索的 embedding 调用会把扫描拖到十几分钟；缓存之后
# 扫描是纯 CPU，测的仍是同一批真实命中，口径不变。
_HIT_CACHE: dict[str, list[dict]] = {}
_REWRITE_CACHE: dict[tuple[str, str], list[dict]] = {}


async def retrieve_hits(query: str, content_by_id: dict[int, str]) -> list[dict]:
    """跑一次混合检索，返回门控需要的最小结构：content + score。"""
    b = er.bm25_search(query, k=er.RECALL_K)
    v = await er.vector_search(query, k=er.RECALL_K)
    fused = er._weighted_fusion(b, v, None)[: er.RECALL_K]
    return [
        {"content": content_by_id.get(cid, ""), "score": score}
        for cid, score in fused
    ]


async def _first_hits(query: str, content_by_id: dict[int, str]) -> list[dict]:
    if query not in _HIT_CACHE:
        _HIT_CACHE[query] = await retrieve_hits(query, content_by_id)
    return _HIT_CACHE[query]


async def _rewritten_hits(
    query: str, rewritten: str, content_by_id: dict[int, str]
) -> list[dict]:
    key = (query, rewritten)
    if key not in _REWRITE_CACHE:
        _REWRITE_CACHE[key] = await retrieve_hits(rewritten, content_by_id)
    return _REWRITE_CACHE[key]


def _gate_path(
    gate: QualityGate,
    query: str,
    hits: list[dict],
    hits_rewrite: dict[str, list[dict]],
) -> GateDecision:
    """按 ``_gate`` 节点的分支顺序走一遍纯判定，不发起检索。

    ``hits_rewrite`` 是「改写后问句 → 命中」的映射，只有真要改写时才查它。
    扫描必须走这条完整路径：只判首轮会漏掉「首轮 REWRITE → 改写后仍 REWRITE
    → 强制转 REFUSE」这条生产里真正拦住样本的路径，扫描表会全零。
    """
    decision = gate.decide(query, hits)

    # 改写只救一次。改写后命中为空时，不再拿改写问句去对**首轮**命中重新判定：
    # 首轮命中是给原问句找的证据，换成改写问句去对只会得到一个不相干的分数，
    # 甚至把本该拒答的样本错误地翻成放行。救不回来就按拒答处理。
    if decision.decision == REWRITE:
        rewritten = gate.rewrite(query)
        if rewritten and rewritten != query:
            hits2 = hits_rewrite.get(rewritten)
            if hits2:
                decision = gate.decide(rewritten, hits2)

    # 改写只能救一次：救不回来就按拒答处理，不带边界证据强行生成
    if decision.decision == REWRITE:
        decision = GateDecision(
            decision=REFUSE,
            reason=f"确定性改写后证据仍不足：{decision.reason}",
            top_score=decision.top_score,
            entity_coverage=decision.entity_coverage,
            entity_hit=decision.entity_hit,
            entity_miss=decision.entity_miss,
        )
    return decision


async def simulate(
    gate: QualityGate, query: str, content_by_id: dict[int, str]
) -> tuple[GateDecision, float, bool]:
    """复刻 Agent 里的门控路径，返回 (最终判定, 门控耗时ms, 是否触发了改写)。

    与 ``_gate`` 节点保持同一套规则：改写只救一次，救不回来就按拒答处理。
    如果这里和线上逻辑分叉，测出来的数字就不是线上行为，所以两边必须同步改。
    """
    t0 = time.monotonic()
    hits = await _first_hits(query, content_by_id)

    # 改写的命中预先取好：判定与阈值无关，取一次即可，扫描复用同一份缓存
    rewritten = gate.rewrite(query)
    hits_rewrite: dict[str, list[dict]] = {}
    if rewritten and rewritten != query:
        hits_rewrite[rewritten] = await _rewritten_hits(query, rewritten, content_by_id)

    decision = _gate_path(gate, query, hits, hits_rewrite)
    return decision, (time.monotonic() - t0) * 1000.0, bool(hits_rewrite)


# ── 指标 ─────────────────────────────────────────────────────────────────────


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = max(0, min(len(s) - 1, int(round(p / 100.0 * (len(s) - 1)))))
    return s[idx]


def print_distribution(title: str, scores: list[float], coverage: list[float]) -> None:
    print(f"\n{title}（{len(scores)} 条）")
    if not scores:
        return
    print(
        f"  融合分  min {min(scores):.4f}  p10 {percentile(scores, 10):.4f}  "
        f"p50 {percentile(scores, 50):.4f}  p90 {percentile(scores, 90):.4f}  "
        f"max {max(scores):.4f}"
    )
    print(
        f"  实体覆盖 min {min(coverage):.2f}  p50 {percentile(coverage, 50):.2f}  "
        f"max {max(coverage):.2f}"
    )


# ── 阈值扫描 ─────────────────────────────────────────────────────────────────


def _rewrite_map(gate: QualityGate, query: str) -> dict[str, list[dict]]:
    """取该问句确定性改写后的命中（走缓存，纯查表不检索）。"""
    rewritten = gate.rewrite(query)
    if rewritten and rewritten != query:
        return {rewritten: _REWRITE_CACHE.get((query, rewritten), [])}
    return {}


def sweep(
    no_answer: list[dict], answerable: list[dict]
) -> list[dict]:
    """在缓存命中上扫描阈值组合，复用与生产完全相同的判定路径。

    扫描时每组阈值都走一遍 ``_gate_path``（首轮判定 + 改写重检索 + 仍不足则
    强制 REFUSE），所以表里的拒答率/误拒率与生产口径同源，可以直接拿来选阈值。
    命中全部来自 ``_HIT_CACHE`` / ``_REWRITE_CACHE``，扫描本身不发检索请求。
    """
    cov_min = 0.60
    rows: list[dict] = []
    for proceed in [round(0.35 + 0.05 * i, 2) for i in range(9)]:      # 0.35~0.75
        for refuse in [round(0.10 + 0.05 * i, 2) for i in range(8)]:   # 0.10~0.45
            if refuse >= proceed:
                continue
            gate = QualityGate(
                proceed_threshold=proceed,
                refuse_threshold=refuse,
                entity_coverage_min=cov_min,
            )

            def final(d: dict) -> str:
                return _gate_path(
                    gate,
                    d["query"],
                    _HIT_CACHE.get(d["query"], []),
                    _rewrite_map(gate, d["query"]),
                ).decision

            caught = sum(1 for d in no_answer if final(d) == REFUSE)
            false_reject = sum(1 for d in answerable if final(d) == REFUSE)
            rows.append(
                {
                    "proceed": proceed,
                    "refuse": refuse,
                    "refuse_rate": caught / len(no_answer),
                    "false_reject_rate": false_reject / len(answerable),
                    "false_reject_n": false_reject,
                    "net": caught / len(no_answer) - false_reject / len(answerable),
                }
            )
    return rows


# ── 主流程 ───────────────────────────────────────────────────────────────────


async def main() -> None:
    parser = argparse.ArgumentParser(description="P4 证据门控评测")
    parser.add_argument("--sweep", action="store_true", help="额外跑阈值扫描")
    parser.add_argument("--json", default=None, help="把结果写成 JSON")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条（调试用）")
    args = parser.parse_args()

    if not er.bm25_store.is_ready:
        er.bm25_store.load(BM25_INDEX_PATH)
    er.bm25_store.set_tokenizer(er.settings.bm25_tokenizer)

    rows = await er.load_chunk_rows()
    content_by_id = {r["db_chunk_id"]: r["content"] for r in rows}

    no_answer = load_no_answer()
    answerable = er.load_queries()
    if args.limit:
        no_answer = no_answer[: args.limit]
        answerable = answerable[: args.limit]

    print(
        f"[gate] 应拒集 {len(no_answer)} 条，有答案集 {len(answerable)} 条，"
        f"索引 {len(rows)} 个 chunk，BM25 分词器 {er.bm25_store.tokenizer}"
    )

    gate = QualityGate()
    print(
        f"[gate] 当前阈值：proceed={gate.proceed_threshold:.2f} "
        f"refuse={gate.refuse_threshold:.2f} "
        f"entity_cov_min={gate.entity_coverage_min:.2f} enabled={gate.enabled}"
    )

    # ── 应拒集：逐条跑完整门控路径 ──
    no_answer_detail: list[dict] = []
    for q in no_answer:
        decision, ms, rewrote = await simulate(gate, q["query"], content_by_id)
        no_answer_detail.append(
            {
                "query": q["query"],
                "expect": q["expect"],
                "why": q.get("why", ""),
                "decision": decision.decision,
                "reason": decision.reason,
                "top_score": round(float(decision.top_score), 4),
                "coverage": round(float(decision.entity_coverage), 4),
                "rewrote": rewrote,
                "ms": round(ms, 1),
            }
        )

    # ── 有答案集：只关心有没有被误拒 ──
    answerable_detail: list[dict] = []
    for q in answerable:
        decision, ms, rewrote = await simulate(gate, q["query"], content_by_id)
        answerable_detail.append(
            {
                "query": q["query"],
                "bucket": q.get("bucket", ""),
                "decision": decision.decision,
                "top_score": round(float(decision.top_score), 4),
                "coverage": round(float(decision.entity_coverage), 4),
                "rewrote": rewrote,
                "ms": round(ms, 1),
            }
        )

    # ── 汇总 ──
    refused_no_answer = sum(1 for d in no_answer_detail if d["decision"] == REFUSE)
    refused_answerable = sum(1 for d in answerable_detail if d["decision"] == REFUSE)
    rewrite_no_answer = sum(1 for d in no_answer_detail if d["rewrote"])
    rewrite_answerable = sum(1 for d in answerable_detail if d["rewrote"])
    ms_all = [d["ms"] for d in no_answer_detail + answerable_detail]

    print("\n" + "=" * 78)
    print("生产口径（含确定性改写重检索）")
    print("=" * 78)
    print(
        f"  拒答率（应拒集 {len(no_answer)} 条）：{refused_no_answer}/{len(no_answer)}"
        f" = {refused_no_answer / len(no_answer):.1%}"
    )
    print(
        f"  误拒率（有答案集 {len(answerable)} 条）：{refused_answerable}/{len(answerable)}"
        f" = {refused_answerable / len(answerable):.1%}"
    )
    print(
        f"  改写触发：应拒集 {rewrite_no_answer} 条，有答案集 {rewrite_answerable} 条"
    )
    print(
        f"  门控耗时：均值 {sum(ms_all) / len(ms_all):.1f} ms  "
        f"P50 {percentile(ms_all, 50):.1f} ms  P95 {percentile(ms_all, 95):.1f} ms"
        f"（含改写时的二次检索，不含 embedding 之外的网络抖动）"
    )

    print("\n应拒集逐条：")
    for d in no_answer_detail:
        flag = "拦住" if d["decision"] == REFUSE else "漏放"
        print(
            f"  [{flag}] {d['expect']:7s} score={d['top_score']:.4f} "
            f"cov={d['coverage']:.2f} {d['query'][:34]}"
        )
        if d["decision"] != REFUSE:
            print(f"            → {d['reason'][:70]}")

    missed = [d for d in answerable_detail if d["decision"] == REFUSE]
    if missed:
        print("\n误拒明细：")
        for d in missed:
            print(
                f"  score={d['top_score']:.4f} cov={d['coverage']:.2f} "
                f"{d['query'][:40]}"
            )

    # ── 分布 ──
    print_distribution(
        "应拒集首轮分数分布",
        [d["top_score"] for d in no_answer_detail],
        [d["coverage"] for d in no_answer_detail],
    )
    print_distribution(
        "有答案集首轮分数分布",
        [d["top_score"] for d in answerable_detail],
        [d["coverage"] for d in answerable_detail],
    )

    # ── 阈值扫描 ──
    sweep_rows: list[dict] = []
    if args.sweep:
        sweep_rows = sweep(no_answer_detail, answerable_detail)

        print("\n" + "=" * 78)
        print("阈值扫描（与生产同一条门控路径）")
        print("=" * 78)
        print(f"  {'proceed':>8} {'refuse':>7} {'拒答率':>8} {'误拒率':>8} {'误拒条数':>9} {'净收益':>8}")
        # 只打印误拒 ≤ 3 条的组合，避免把「全拒」这种无意义的组合排在前面
        shown = [r for r in sweep_rows if r["false_reject_n"] <= 3]
        shown.sort(key=lambda r: (r["net"], r["refuse_rate"]), reverse=True)
        for r in shown[:12]:
            print(
                f"  {r['proceed']:>8.2f} {r['refuse']:>7.2f} "
                f"{r['refuse_rate']:>8.1%} {r['false_reject_rate']:>8.1%} "
                f"{r['false_reject_n']:>9d} {r['net']:>8.3f}"
            )
        if shown:
            best = shown[0]
            print(
                f"\n  误拒 ≤3 条下最优：proceed={best['proceed']:.2f} "
                f"refuse={best['refuse']:.2f} → 拒答率 {best['refuse_rate']:.1%}，"
                f"误拒 {best['false_reject_n']} 条"
            )
            print(
                "  注意：扫描用的是改写前分数，生产里改写可能把边界样本救回来，"
                "所以实际拒答率 ≥ 表中值、误拒率 ≤ 表中值。"
            )

    if args.json:
        payload = {
            "thresholds": {
                "proceed": gate.proceed_threshold,
                "refuse": gate.refuse_threshold,
                "entity_cov_min": gate.entity_coverage_min,
            },
            "no_answer": no_answer_detail,
            "answerable": answerable_detail,
            "sweep": sweep_rows,
        }
        Path(args.json).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\n[gate] 明细已写入 {args.json}")


if __name__ == "__main__":
    asyncio.run(main())
