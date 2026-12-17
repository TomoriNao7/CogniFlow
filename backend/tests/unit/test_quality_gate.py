"""证据门控（Quality Gate）纯函数单测，零外部依赖。

覆盖三态边界：空 hits、高分+实体覆盖、低分+低覆盖、中间区间改写、
门控关闭降级、实体抽取白名单、确定性改写。
"""

from __future__ import annotations

import pytest

from app.rag.quality_gate import PROCEED, REFUSE, REWRITE, GateDecision


def test_empty_hits_refuse(gate):
    result = gate.decide("iPhone 15 Pro 多少钱", [])
    assert result.decision == REFUSE
    assert "为空" in result.reason


def test_high_score_with_entity_proceed(gate):
    # 查询含型号实体 K8 + 品类词「手机」，证据里都出现 → 覆盖率 100% 且分数达标
    hits = [{"content": "K8 手机售价 1999 元", "score": 0.8}]
    result = gate.decide("K8 手机多少钱", hits)
    assert result.decision == PROCEED
    assert result.entity_coverage == 1.0
    assert set(result.entity_hit) == {"K8", "手机"}


def test_high_score_no_entity_proceed_via_score(gate):
    # 抽不到硬实体（纯品牌词/纯数字）时覆盖率记 1.0，交给分数判据
    hits = [{"content": "iPhone 15 Pro 售价 7999 元", "score": 0.8}]
    result = gate.decide("iPhone 15 Pro 多少钱", hits)
    assert result.decision == PROCEED
    assert result.entity_coverage == 1.0


def test_low_score_low_coverage_refuse(gate):
    hits = [{"content": "无关内容", "score": 0.1}]
    result = gate.decide("K8 手机多少钱", hits)
    assert result.decision == REFUSE
    assert "K8" in result.entity_miss


def test_middle_score_rewrite(gate):
    # 分数落在 (refuse_threshold, proceed_threshold) 区间
    hits = [{"content": "手机相关介绍", "score": 0.45}]
    result = gate.decide("K8 手机怎么样", hits)
    assert result.decision == REWRITE


def test_high_score_low_coverage_rewrite(gate):
    # 高分但实体没对上：不能放行，也不能直接拒（区间内 → 改写重检索）
    hits = [{"content": "完全无关的宣传语", "score": 0.8}]
    result = gate.decide("K8 手机怎么样", hits)
    assert result.decision == REWRITE
    assert result.top_score == pytest.approx(0.8)


def test_gate_disabled_always_proceed(gate):
    gate.enabled = False
    result = gate.decide("任意问题", [])
    assert result.decision == PROCEED
    assert result.entity_coverage == 1.0


def test_query_without_entities_coverage_one(gate):
    coverage, hit, miss = gate._coverage("你好，请问怎么退货", [])
    assert coverage == 1.0
    assert hit == [] and miss == []


def test_extract_entities_keeps_model_and_category():
    entities = gate_entities("K8 手机 k8 多少钱")
    assert entities == ["K8", "手机"]


def test_extract_entities_drops_pure_brand_and_numbers():
    # 纯品牌词与纯数字不作为硬实体（避免假覆盖误杀）
    assert gate_entities("iPhone 15 Pro 多少钱") == []
    assert gate_entities("iPhone 16 多少钱") == []


def gate_entities(query):
    from app.rag.quality_gate import QualityGate

    return QualityGate(
        proceed_threshold=0.55, refuse_threshold=0.30,
        entity_coverage_min=0.60, enabled=True,
    )._extract_entities(query)


def test_rewrite_normalizes_punctuation_and_alias():
    from app.rag.quality_gate import QualityGate

    g = QualityGate(proceed_threshold=0.55, refuse_threshold=0.30,
                    entity_coverage_min=0.60, enabled=True)
    rewritten = g.rewrite("苹果手机，多少钱？")
    assert "iPhone" in rewritten
    assert "，" not in rewritten  # 中文标点被清成空格
    assert rewritten == "iPhone手机 多少钱"


def test_gate_decision_to_dict():
    d = GateDecision(decision=PROCEED, reason="ok", top_score=0.7,
                     entity_coverage=1.0, entity_hit=["K8"], entity_miss=[])
    out = d.to_dict()
    assert out["decision"] == PROCEED
    assert out["entity_hit"] == ["K8"]
    assert out["entity_miss"] == []
