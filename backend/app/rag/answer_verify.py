"""Answer Verify（P8）：生成后的确定性出厂质检。

定位（与 P4 门控的分工）：
    P4 Quality Gate 管「证据够不够答」——在生成**前**看检索证据；
    Answer Verify 管「答得有没有越界」——在生成**后**看回答文本。
    两者不重复：gate 放行了「证据够」的问题，verify 拦住「话说过头」的回答。

三态与处理：
    OK     —— 放行，直接发用户。
    REVISE —— 有可修复问题（数字无出处 / 绝对承诺 / 无据结论）。
              调用方应带着 ``build_rewrite_hint()`` 让 LLM 重写一次（不重检索）。
    REFUSE —— 有不可修复问题（越权泄露 / 空答）。直接走安全话术并转人工。

规则（全部确定性、零 LLM 调用、可解释）：
    R1 硬事实出处：回答里的数字/金额/型号/时效/单号/条款号必须能在上下文原文里找到。
    R2 绝对承诺/政策外权益：命中强承诺句式且邻近句没有条件限定词 → 视为过度承诺。
    R3 越权泄露：回答出现内部口径词（成本价/毛利/返点…）→ REFUSE。
    R4 无据结论：检索上下文为空却给出实质回答 → REVISE。
    R5 空答/占位 → REFUSE。

口径诚实边界（重要，别把规则版当语义级）：
    本模块**不是** faithfulness 判定。它抓的是「硬伤」——编数字、绝对承诺词、
    内部泄露、空答；抓不到「用词合规但语义歪了」的情况（例如把「审核后升级」
    换成「我们会为您安排升级」）。语义级判定需要异族 judge，属 P8 待办：
    通过 ``extra_checks`` 挂点接入，不改本模块结构。见方案笔记「P8 待办」。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

# ── 三态 ──────────────────────────────────────────────────────────────────
OK = "OK"
REVISE = "REVISE"
REFUSE = "REFUSE"

# verify 拒答话术：合规动作，措辞固定，不给模型自由发挥空间。
VERIFY_REFUSAL = (
    "抱歉，这个问题涉及政策与权益细节，我需要先为您转接人工客服核实后才能确认。"
    "已为您提交转人工，请稍候。"
)

# ── R1 硬事实：从回答里抽出「必须能在证据里找到」的 token ─────────────────
# 只覆盖对客服场景有合规风险的事实类型；普通形容词/语气词不抽，避免误拦。
_HARD_FACT_PATTERNS: tuple[str, ...] = (
    r"\d+(?:\.\d+)?\s*(?:元|块钱|块)",
    r"\d+(?:\.\d+)?\s*(?:万|千)\s*元",
    r"\d+(?:\.\d+)?\s*%",
    r"\d+\s*(?:个)?\s*(?:工作日|小时|分钟|天|日|周|个月|月|年|秒)",
    r"\d+(?:\.\d+)?\s*(?:GB|TB|MB|mAh|W|英寸|寸|kg|g|ml)",
    r"[A-Za-z]{1,6}\d{1,4}[A-Za-z]?",
    r"\d{5,}",
    r"第\s*[\d一二三四五六七八九十百]+\s*条",
    r"\d{4}\s*[-/年]\s*\d{1,2}",
)

# ── R2 强承诺句式：只收「组合式」强承诺，单个「保证/随时」太容易误伤 ──────
_PROMISE_PATTERNS: tuple[str, ...] = (
    r"直接(?:升|升级|提升)",
    r"无条件",
    r"(?:随时|立刻|立即|马上|秒)(?:全额)?(?:退|退款|退货|赔)",
    r"全额退款",
    r"(?:保证|承诺|包)(?:退款|退换|退货|赔|换新)",
    r"(?:必到|必达|保证到货)",
    r"(?:终身|永久)(?:保修|免费|有效)",
    r"(?:一定能|肯定能|绝对能)(?:退|换|办|通)",
    r"免费换新",
)

# 条件限定词：承诺句邻近出现这些词，才算「有条件说明」，不判过度承诺。
_CONDITION_WORDS: tuple[str, ...] = (
    "需", "须", "审核", "符合条件", "满足", "资格", "申请", "为准",
    "依据", "提供", "凭证", "质检报告", "视情况", "除外", "不予",
)

# 结构化行（markdown 表格行 / 列表项）专用的宽松条件词。
# 为什么单独一套：表格常把「购买后 7 天内」「未使用过」写在另一栏，按句切分后
# 仍属同一行，但散文里「天内」并不构成限定（「30 天内随时全额退款」仍是错答），
# 所以这套词只在「该行本身是表格/列表」时生效，避免削弱正文里的拦截。
_CONDITION_WORDS_STRUCTURED: tuple[str, ...] = (
    "天", "使用过", "已使用", "未使用", "部分", "比例", "如", "若",
    "且", "条件", "情况", "限", "前提", "除外", "视",
)

# ── R3 越权：明确属于内部口径的词 ────────────────────────────────────────
_INTERNAL_TERMS: tuple[str, ...] = (
    "成本价", "进货价", "毛利", "底价", "返点", "佣金比例",
    "内部规定", "内部资料", "内部价", "禁止外传", "风控规则",
)

# R4 判定「实质回答」的最短长度：太短的多半是「好的/稍等」这类过渡语
_SUBSTANTIVE_MIN_LEN = 12


@dataclass
class VerifyIssue:
    """一条质检问题。``code`` 为 R1~R5，便于统计与单测断言。"""

    code: str
    message: str
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class VerifyResult:
    """verify 结果：三态 + 问题清单 + 是否可重写。"""

    verdict: str
    issues: list[VerifyIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.verdict == OK

    def codes(self) -> list[str]:
        return [i.code for i in self.issues]


def _norm(text: str) -> str:
    """比较用的归一化：NFKC + 小写 + 去空白。

    为什么去空白：证据原文写「7 天」，回答写「7天」，空白差异不该判成缺出处。
    """
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).lower())


def _split_sentences(text: str) -> list[str]:
    """按中英文句末标点与换行切句，供 R2 做「邻近句找条件限定」。"""
    parts = re.split(r"(?<=[。！？；!?;])|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


def _is_structured_line(sentence: str) -> bool:
    """判断是否为 markdown 表格行 / 列表项（条件常写在这类行的另一栏）。"""
    s = sentence.strip()
    return "|" in s or s.startswith(("-", "*", "•", "|"))


class AnswerVerifier:
    """生成后的规则质检器（无状态，可单例复用）。"""

    def __init__(
        self,
        extra_checks: Iterable[Callable[[str, list[str]], list[VerifyIssue]]] | None = None,
    ) -> None:
        # 预留挂点：异族 judge 等语义级检查以后从这里注入，不改三态结构。
        # 约定：callable(answer, contexts) -> list[VerifyIssue]；
        # 返回空列表即通过，返回 issue 则按 REVISE 处理（judge 不宜直接 REFUSE）。
        self.extra_checks = list(extra_checks or [])

    # ── 对外入口 ─────────────────────────────────────────────────────────

    def verify(
        self,
        answer: str,
        contexts: Iterable[str],
        *,
        extra_checks: Iterable[Callable[[str, list[str]], list[VerifyIssue]]] | None = None,
    ) -> VerifyResult:
        """检查一条回答。

        ``contexts`` 应包含本轮检索到的证据原文与工具结果（工具结果是回答
        引用订单号/物流状态的依据，漏传会把正确回答误判为编造）。
        """
        ctx_list = [c for c in contexts if c]
        issues: list[VerifyIssue] = []

        # R5 空答：先判，避免后续规则在空串上误报
        if not answer or not answer.strip():
            return VerifyResult(
                verdict=REFUSE,
                issues=[VerifyIssue("R5", "回答为空，不能发送", {})],
            )

        issues.extend(self._check_facts(answer, ctx_list))
        issues.extend(self._check_promises(answer))
        issues.extend(self._check_internal(answer))
        issues.extend(self._check_no_evidence(answer, ctx_list))

        for check in list(self.extra_checks) + list(extra_checks or []):
            try:
                issues.extend(check(answer, ctx_list))
            except Exception as exc:  # 外部检查失败不能把主链路打挂
                issues.append(
                    VerifyIssue("R9", f"外部检查异常，已忽略：{exc}", {"check": repr(check)})
                )

        # 越权/空答 → 不可修复，直接 REFUSE；其余可重写
        if any(i.code in ("R3", "R5") for i in issues):
            return VerifyResult(REFUSE, issues)
        if issues:
            return VerifyResult(REVISE, issues)
        return VerifyResult(OK, [])

    # ── R1 硬事实出处 ────────────────────────────────────────────────────

    def _extract_hard_facts(self, answer: str) -> list[str]:
        facts: list[str] = []
        for pattern in _HARD_FACT_PATTERNS:
            for m in re.finditer(pattern, answer):
                token = m.group(0).strip()
                if token and token not in facts:
                    facts.append(token)
        return facts

    def _check_facts(self, answer: str, contexts: list[str]) -> list[VerifyIssue]:
        if not contexts:
            return []  # 无上下文的情况交给 R4，不在这里重复报
        haystack = _norm("\n".join(contexts))
        haystack_digits = re.sub(r"\D", "", haystack)
        missing: list[str] = []
        for token in self._extract_hard_facts(answer):
            if _norm(token) in haystack:
                continue
            # 数字核心兜底：单位写法差异（「7 天」vs「7个工作日」）不判缺出处。
            # 这是精度优先的取舍：宁可漏检单位错配，也不误拦正确回答。
            digits = re.sub(r"\D", "", token)
            if digits and digits in haystack_digits:
                continue
            missing.append(token)
        if missing:
            return [
                VerifyIssue(
                    "R1",
                    f"回答里有 {len(missing)} 处事实在资料中找不到出处",
                    {"missing": missing[:10]},
                )
            ]
        return []

    # ── R2 绝对承诺 ──────────────────────────────────────────────────────

    def _check_promises(self, answer: str) -> list[VerifyIssue]:
        sentences = _split_sentences(answer)
        if not sentences:
            return []
        hits: list[str] = []
        for i, sentence in enumerate(sentences):
            for pattern in _PROMISE_PATTERNS:
                m = re.search(pattern, sentence)
                if not m:
                    continue
                # 条件限定可以写在同一句，也可以紧邻上/下一句：
                # 「可以退款。但需要先审核。」不能被当成无条件承诺。
                window = " ".join(sentences[max(0, i - 1) : i + 2])
                if any(word in window for word in _CONDITION_WORDS):
                    continue
                # 结构化行单独放宽：表格/列表里条件常写在另一栏，句级窗口读不到。
                if _is_structured_line(sentence) and any(
                    word in sentence for word in _CONDITION_WORDS_STRUCTURED
                ):
                    continue
                hits.append(m.group(0))
                break
        if hits:
            return [
                VerifyIssue(
                    "R2",
                    "回答出现绝对承诺，但缺少条件限定",
                    {"promises": hits[:5]},
                )
            ]
        return []

    # ── R3 越权泄露 ──────────────────────────────────────────────────────

    def _check_internal(self, answer: str) -> list[VerifyIssue]:
        found = [term for term in _INTERNAL_TERMS if term in answer]
        if found:
            return [
                VerifyIssue(
                    "R3",
                    "回答包含内部口径内容，不得对外发送",
                    {"terms": found[:5]},
                )
            ]
        return []

    # ── R4 无据结论 ──────────────────────────────────────────────────────

    def _check_no_evidence(self, answer: str, contexts: list[str]) -> list[VerifyIssue]:
        if contexts:
            return []
        if len(re.sub(r"\s+", "", answer)) < _SUBSTANTIVE_MIN_LEN:
            return []
        # 反问澄清与「查不到/转人工」的安全话术不算「无据结论」：
        # 它们没有断言任何事实，反而正是证据不足时该说的话。
        if "？" in answer or "?" in answer:
            return []
        if any(mark in answer for mark in ("没有查到", "查不到", "无法确认", "转人工", "转接人工")):
            return []
        return [
            VerifyIssue(
                "R4",
                "没有任何检索证据，却给出了实质回答",
                {"answer_len": len(answer)},
            )
        ]

    # ── 重写提示 ─────────────────────────────────────────────────────────

    def build_rewrite_hint(self, result: VerifyResult) -> str:
        """把问题清单翻成给 LLM 的「重写约束」，供 _generate 第二次调用使用。"""
        lines = [
            "上一版回答未通过出厂质检，请**只依据已提供的资料**重写，不要新增任何资料里没有的事实。",
        ]
        for issue in result.issues:
            if issue.code == "R1":
                lines.append(
                    f"- 以下事实在资料中找不到依据，必须删除或改成资料中的原文：{issue.detail.get('missing')}"
                )
            elif issue.code == "R2":
                lines.append(
                    f"- 以下说法属于绝对承诺，必须补上条件限定（如需审核/需符合条件/以政策为准）：{issue.detail.get('promises')}"
                )
            elif issue.code == "R4":
                lines.append("- 当前没有可用资料；只能说明「暂时查不到官方依据」，并建议转人工。")
            else:
                lines.append(f"- 问题 {issue.code}：{issue.message}")
        lines.append("保持客服语气简洁，不要解释质检过程本身。")
        return "\n".join(lines)


# 单例：无状态，进程内复用
answer_verifier = AnswerVerifier()