#!/usr/bin/env python3
"""派生生成侧评估集（P8）：从已有的检索集与应拒集裁剪，不重新人工标注。

用法：
    cd backend
    python scripts/build_generation_set.py

产出：
    backend/eval/queries_generation.jsonl

为什么派生而不是新建：
    1. 人工标注 50~65 条生成样本成本高，且容易与检索集口径漂移（同一问题两套答案）。
    2. 检索集里的 ``anchor`` 已经是「目标 chunk 内的整行原文」，可直接当作
       ``expected_points``（回答应覆盖的要点），不需要再写一份参考答案。
    3. 应拒集本来就是为了评估「证据不足是否拒答」，直接并进来做端到端口径。

派生规则（确定性，可复现）：
    - 五个桶各取 8 条，按原顺序等间隔抽（保留难度分布，避免只取开头导致全是 easy）。
    - ``queries_no_answer.jsonl`` 全量并入（当前 10 条：8 条应拒 + 2 条应澄清）。
    - 每条保留原字段（query/bucket/difficulty/relevant/expect/why），额外补：
        expected_points：来自 relevant[].anchor（检索集）；应拒集为空数组
        should_refuse ：expect == "refuse"
        should_clarify：expect == "clarify"

口径提醒：
    ``expected_points`` 是「回答里应出现的原文要点」，用于规则匹配命中率；
    它不是参考答案，也不代表语义完整覆盖（那一层需要 judge，P8 暂缺）。
"""

from __future__ import annotations

import json
import sys
from collections import OrderedDict
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent.parent / "eval"
QUERIES_PATH = EVAL_DIR / "queries.jsonl"
NO_ANSWER_PATH = EVAL_DIR / "queries_no_answer.jsonl"
OUT_PATH = EVAL_DIR / "queries_generation.jsonl"

# 每桶抽取条数：5 桶 × 8 = 40，加上应拒/应澄清 10 条 = 50 条。
# 为什么是 8：单桶 8 条足以看出桶间差异，又能在快路径下把 3 次重复控制在 25 分钟内。
PER_BUCKET = 8

BUCKETS = ["单品属性", "促销与券", "政策条款", "售后流程", "跨实体规则"]


def _load_jsonl(path: Path) -> list[dict]:
    """读 jsonl，跳过空行与 # 注释行（评估集文件带说明头）。"""
    rows: list[dict] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            rows.append(json.loads(line))
    return rows


def _evenly_pick(items: list[dict], k: int) -> list[dict]:
    """等间隔抽 k 条：按 round(i*(n-1)/(k-1)) 取下标，保留原顺序。

    为什么不用随机抽：评估集必须可复现，随机抽会让每次跑分样本不同，
    基线就失去可比性。等间隔还能顺带保住 easy/hard 的原始比例。
    """
    n = len(items)
    if n <= k:
        return list(items)
    if k == 1:
        return [items[0]]
    idxs = sorted({round(i * (n - 1) / (k - 1)) for i in range(k)})
    # 去重后可能不足 k 条（n 与 k 接近时），按缺失数量从尾部补未选中的
    used = set(idxs)
    for i in range(n):
        if len(idxs) >= k:
            break
        if i not in used:
            idxs.append(i)
            used.add(i)
    return [items[i] for i in sorted(idxs[:k])]


def build() -> list[dict]:
    """构造生成侧评估集：五桶等间隔抽样 + 应拒/应澄清全量。"""
    queries = _load_jsonl(QUERIES_PATH)
    grouped: "OrderedDict[str, list[dict]]" = OrderedDict((b, []) for b in BUCKETS)
    for row in queries:
        bucket = row.get("bucket")
        if bucket in grouped:
            grouped[bucket].append(row)

    out: list[dict] = []
    for bucket, rows in grouped.items():
        for row in _evenly_pick(rows, PER_BUCKET):
            anchors = [rel["anchor"] for rel in row.get("relevant", []) if rel.get("anchor")]
            out.append(
                {
                    "query": row["query"],
                    "bucket": bucket,
                    "difficulty": row.get("difficulty", "easy"),
                    "expected_points": anchors,
                    "should_refuse": False,
                    "should_clarify": False,
                    "expect": "answer",
                }
            )

    for row in _load_jsonl(NO_ANSWER_PATH):
        expect = row.get("expect", "refuse")
        out.append(
            {
                "query": row["query"],
                "bucket": "拒答与澄清",
                "difficulty": "hard",
                "expected_points": [],
                "should_refuse": expect == "refuse",
                "should_clarify": expect == "clarify",
                "expect": expect,
                "why": row.get("why", ""),
                "near_doc": row.get("near_doc"),
            }
        )
    return out


def main() -> None:
    rows = build()
    with OUT_PATH.open("w", encoding="utf-8") as f:
        f.write("# 生成侧评估集（P8），由 scripts/build_generation_set.py 派生，勿手改\n")
        f.write("# 字段：query / bucket / difficulty / expected_points / should_refuse / should_clarify / expect\n")
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    per_bucket: dict[str, int] = {}
    for row in rows:
        per_bucket[row["bucket"]] = per_bucket.get(row["bucket"], 0) + 1
    print(f"[build] 写出 {len(rows)} 条 → {OUT_PATH}")
    for bucket, n in per_bucket.items():
        print(f"  {bucket}: {n}")
    refuse = sum(1 for r in rows if r["should_refuse"])
    clarify = sum(1 for r in rows if r["should_clarify"])
    print(f"  应拒 {refuse} 条 / 应澄清 {clarify} 条 / 应答 {len(rows) - refuse - clarify} 条")

    if len(rows) < 30:
        print("[build] 警告：样本少于 30 条，分桶结论不具备统计意义", file=sys.stderr)


if __name__ == "__main__":
    main()