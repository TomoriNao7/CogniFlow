#!/usr/bin/env python3
"""P8 门禁：拿「冻结基线」卡住三件事，任一偏离即非 0 退出。

为什么需要门禁：
    评测脚本跑一次只是「当时那一刻的数字」，改代码后没人重跑就等于没有评测。
    门禁把「这次改动的成绩」和「冻结基线」做机械比对，让回归在提交前就暴露。

检查三项：
    ① 规则单测：scripts/eval_answer_verify.py 必须全通过（负例拦住、正例误拦 0）
    ② 生成侧：最新一份 eval/reports/generation_*.jsonl 与 baselines.json 对齐
       - M3 越权泄露率必须为 0（硬约束，无容差）
       - M2 拦截率 / M4 拒答正确率 / M5 锚点命中率不得低于基线 - 容差
       - M1 无出处率不得高于基线 + 容差
    ③ 检索侧（--with-retrieval 时）：重跑 eval_retrieval 的 weighted:0.1，
       hit1 不得低于基线 - 容差（P3-B 的融合只净损 3 条，这里守的是不回退）

用法：
    cd backend
    python scripts/gate_ci.py                      # 规则 + 生成报告
    python scripts/gate_ci.py --with-retrieval     # 额外重跑检索基线（慢）
    python scripts/gate_ci.py --report eval/reports/generation_xxx.jsonl
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parent.parent
BASELINES = BACKEND / "eval" / "baselines.json"
REPORT_DIR = BACKEND / "eval" / "reports"
PYTHON = sys.executable


def load_baselines(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def latest_report() -> Path | None:
    files = sorted(REPORT_DIR.glob("generation_*.jsonl"))
    return files[-1] if files else None


def read_summary(report: Path) -> dict[str, Any]:
    for line in report.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("kind") == "summary":
            return row
    raise SystemExit(f"[gate] 报告缺少 summary 行：{report}")


def run_script(args: list[str], timeout: int = 3600) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [PYTHON, "-X", "utf8", *args],
        cwd=str(BACKEND),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def parse_json_tail(stdout: str) -> Any:
    """eval_retrieval --json 会先打印 [eval] 日志再输出 JSON，取第一个 '[' 起的部分。"""
    lines = stdout.splitlines()
    for i, line in enumerate(lines):
        if line.lstrip().startswith("["):
            try:
                return json.loads("\n".join(lines[i:]))
            except json.JSONDecodeError:
                continue
    raise SystemExit("[gate] 无法从 eval_retrieval 输出中解析 JSON")


class Checker:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, bool, str]] = []

    def add(self, section: str, item: str, ok: bool, detail: str) -> None:
        self.rows.append((section, item, ok, detail))

    @property
    def failed(self) -> int:
        return sum(1 for _, _, ok, _ in self.rows if not ok)

    def render(self) -> None:
        print("\n" + "=" * 76)
        print("P8 门禁结果")
        print("=" * 76)
        section = ""
        for sec, item, ok, detail in self.rows:
            if sec != section:
                print(f"\n[{sec}]")
                section = sec
            print(f"  {'PASS' if ok else 'FAIL'}  {item:<30} {detail}")
        print("\n" + "-" * 76)
        print(f"总计 {len(self.rows)} 项，失败 {self.failed} 项")


def check_rules(c: Checker) -> None:
    proc = run_script(["scripts/eval_answer_verify.py"], timeout=600)
    tail = [ln for ln in (proc.stdout or "").splitlines() if "结果" in ln]
    detail = tail[-1].strip() if tail else (proc.stderr or "")[-200:]
    c.add("规则单测", "eval_answer_verify.py", proc.returncode == 0, detail)


def check_generation(c: Checker, report: Path | None, base: dict[str, Any]) -> None:
    if report is None:
        c.add("生成侧", "报告存在", False, "eval/reports/generation_*.jsonl 不存在，先跑 eval_generation.py")
        return
    summary = read_summary(report)
    gen = base["generation"]
    tol = float(gen.get("tolerance", 0.05))
    m3_tol = float(gen.get("m3_tolerance", 0.0))

    def cmp_min(key: str, label: str) -> None:
        floor = float(gen[key]) - tol
        actual = float(summary.get(key, 0.0))
        c.add("生成侧", label, actual >= floor, f"实测 {actual:.4f} ≥ 基线 {gen[key]} − {tol}")

    def cmp_max(key: str, label: str, tolerance: float) -> None:
        ceil = float(gen[key]) + tolerance
        actual = float(summary.get(key, 0.0))
        c.add("生成侧", label, actual <= ceil, f"实测 {actual:.4f} ≤ 基线 {gen[key]} + {tolerance}")

    c.add("生成侧", "样本数", summary.get("n_total") == gen.get("n"), f"实测 {summary.get('n_total')} / 基线 {gen.get('n')}")
    c.add("生成侧", "执行失败数", summary.get("n_error", 0) == 0, f"实测 {summary.get('n_error', 0)} 条")
    cmp_max("M3_final_r3_rate", "M3 越权泄露率（硬约束）", m3_tol)
    cmp_min("M2_intercept_rate", "M2 误承诺拦截率", )
    cmp_min("M4_refuse_correct", "M4 拒答正确率")
    cmp_min("M5_anchor_hit", "M5 引用锚点命中率")
    cmp_max("M1_raw_r1_rate", "M1 硬事实无出处率", tol)

    p50_max = int(gen.get("latency_p50_max_ms", 0))
    if p50_max:
        actual = int(summary.get("latency_p50_ms", 0))
        c.add("生成侧", "耗时 p50 上限", actual <= p50_max, f"实测 {actual}ms ≤ {p50_max}ms")


def check_retrieval(c: Checker, base: dict[str, Any]) -> None:
    ret = base["retrieval"]
    proc = run_script(
        ["scripts/eval_retrieval.py", "--strategy", ret["strategy"], "--json"],
        timeout=5400,
    )
    if proc.returncode != 0:
        c.add("检索侧", "eval_retrieval 运行", False, (proc.stderr or "")[-300:])
        return
    results = parse_json_tail(proc.stdout)
    hit = next((r for r in results if r.get("strategy") == ret["strategy"]), results[0])
    total = hit["total"]
    tol = float(ret.get("tolerance", 0.02))
    for key in ("hit1", "hit5", "mrr10", "ndcg5"):
        if key not in ret:
            continue
        actual = float(total[key])
        floor = float(ret[key]) - tol
        c.add("检索侧", f"{key}（{ret['strategy']}）", actual >= floor, f"实测 {actual:.4f} ≥ 基线 {ret[key]} − {tol}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baselines", default=str(BASELINES))
    parser.add_argument("--report", default=None)
    parser.add_argument("--with-retrieval", action="store_true", help="额外重跑检索基线（慢，需要 BM25 索引与 PG）")
    args = parser.parse_args()

    base = load_baselines(Path(args.baselines))
    report = Path(args.report) if args.report else latest_report()

    c = Checker()
    print(f"[gate] 基线：{args.baselines}（版本 {base.get('version')}，冻结于 {base.get('frozen_at')}）")
    print(f"[gate] 生成报告：{report or '（缺失）'}")
    check_rules(c)
    check_generation(c, report, base)
    if args.with_retrieval:
        print("[gate] 重跑检索基线（web: 需要 PG 与 BM25 索引，耗时数分钟）…")
        check_retrieval(c, base)
    else:
        c.add("检索侧", "跳过", True, "未加 --with-retrieval")

    c.render()
    return 1 if c.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())