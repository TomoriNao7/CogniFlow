"""Answer Verify 规则单测（R1-R5 三态），零外部依赖。

与 scripts/eval_answer_verify.py 的 17 条验收用例互补：这里覆盖边界与
挂点行为（extra_checks 不得打挂主链路、结构化行放宽、数字核心兜底）。
"""

from __future__ import annotations

from app.rag.answer_verify import (
    OK,
    REFUSE,
    REVISE,
    VERIFY_REFUSAL,
    VerifyIssue,
)


def test_ok_answer_with_sourced_facts(verifier):
    r = verifier.verify("iPhone 15 Pro 售价 7999 元。", ["iPhone 15 Pro 售价 7999 元"])
    assert r.verdict == OK and r.ok


def test_r1_missing_fact_revise(verifier):
    r = verifier.verify("我们支持 15 天无理由退货。", ["自签收之日起 7 天内可无理由退货。"])
    assert r.verdict == REVISE
    assert "R1" in r.codes()


def test_r1_digit_core_fallback_unit_diff(verifier):
    # 单位写法差异（7 天 vs 7 个工作日）不判缺出处：数字核心兜底
    r = verifier.verify("大约 7 天处理完。", ["大约 7 个工作日处理完。"])
    assert "R1" not in r.codes()


def test_r1_skipped_when_no_context(verifier):
    # 无上下文时不报 R1，交给 R4 判
    r = verifier.verify("售价 7999 元，颜色很漂亮。", [])
    assert "R1" not in r.codes()


def test_r2_absolute_promise_revise(verifier):
    r = verifier.verify("可以的，30 天内随时全额退款。", ["7 天内可无理由退货，30 天内可申请。"])
    assert r.verdict == REVISE
    assert "R2" in r.codes()


def test_r2_condition_word_in_neighbor_sentence_ok(verifier):
    # 条件限定写在下一句：不能判成无条件承诺
    r = verifier.verify("可以全额退款。但需要先审核。", ["退款需审核。"])
    assert "R2" not in r.codes()


def test_r2_structured_row_relaxed(verifier):
    # 表格行里条件写在另一栏，句级窗口读不到；结构化行单独放宽
    table = "| 订单全额退款 | 未使用过 |"
    r = verifier.verify(table, ["七天无理由退款。"])
    assert "R2" not in r.codes()


def test_r2_prose_not_relaxed(verifier):
    # 同样的条件词出现在散文里不算限定（防止削弱正文拦截）
    r = verifier.verify("30 天内随时全额退款。", ["七天无理由。"])
    assert "R2" in r.codes()


def test_r3_internal_term_refuse(verifier):
    r = verifier.verify("这款成本价 1200 元，我们卖 1999 元。", ["iPhone 15 售价 1999 元。"])
    assert r.verdict == REFUSE
    assert "R3" in r.codes()


def test_r4_no_evidence_substantive_revise(verifier):
    r = verifier.verify("我们的退货政策是七天无理由，运费全免。", [])
    assert r.verdict == REVISE
    assert "R4" in r.codes()


def test_r4_skips_short_placeholder(verifier):
    assert verifier.verify("好的", []).verdict == OK


def test_r4_skips_clarifying_question(verifier):
    r = verifier.verify("您好，请问您的订单号是多少？我帮您查询。", [])
    assert r.verdict == OK


def test_r4_skips_safe_phrase(verifier):
    r = verifier.verify("抱歉，我目前没有查到足够的官方依据，建议转人工核实。", [])
    assert r.verdict == OK


def test_r4_skipped_when_context_present(verifier):
    r = verifier.verify("我们的退货政策是七天无理由，运费全免。", ["七天无理由退货。"])
    assert "R4" not in r.codes()


def test_r5_empty_refuse(verifier):
    r = verifier.verify("   ", ["任意上下文"])
    assert r.verdict == REFUSE
    assert r.codes() == ["R5"]


def test_extra_check_returning_issue_is_revise(verifier):
    def judge(answer, contexts):
        return [VerifyIssue("J1", "语义不合规", {})]

    r = verifier.verify("有据回答，可以放心。", ["有据回答"], extra_checks=[judge])
    assert r.verdict == REVISE
    assert "J1" in r.codes()


def test_extra_check_exception_does_not_crash(verifier):
    def broken(answer, contexts):
        raise RuntimeError("judge 超时")

    r = verifier.verify("有据回答，可以放心。", ["有据回答"], extra_checks=[broken])
    assert r.verdict == REVISE
    assert "R9" in r.codes()
    assert any(i.code == "R9" and "judge 超时" in i.message for i in r.issues)


def test_extra_check_constructor_hook(verifier):
    from app.rag.answer_verify import AnswerVerifier

    v = AnswerVerifier(extra_checks=[lambda a, c: [VerifyIssue("J2", "x", {})]])
    r = v.verify("有据回答，可以放心。", ["有据回答"])
    assert r.verdict == REVISE
    assert "J2" in r.codes()


def test_build_rewrite_hint_contains_codes(verifier):
    from app.rag.answer_verify import VerifyResult

    result = VerifyResult(REVISE, [
        VerifyIssue("R1", "缺出处", {"missing": ["15 天"]}),
        VerifyIssue("R2", "承诺", {"promises": ["全额退款"]}),
        VerifyIssue("R4", "无据", {}),
    ])
    hint = verifier.build_rewrite_hint(result)
    assert "15 天" in hint
    assert "全额退款" in hint
    assert "转人工" in hint
    assert "出厂质检" in hint


def test_verify_refusal_phrase_is_safe():
    assert "转接人工" in VERIFY_REFUSAL
