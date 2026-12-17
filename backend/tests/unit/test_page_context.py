"""方案甲页面上下文（page_context）纯函数单测，零外部依赖。"""

from __future__ import annotations

from app.harness.page_context import (
    _ALLOWED_KEYS,
    _MAX_BLOCK_LEN,
    _MAX_VALUE_LEN,
    build_page_context_block,
)


def test_whitelist_and_unknown_dropped():
    block = build_page_context_block(
        {"page": "product_detail", "product_id": "P1001", "evil": "x"}
    )
    assert "page: product_detail" in block
    assert "product_id: P1001" in block
    assert "evil" not in block


def test_header_declares_not_evidence():
    block = build_page_context_block({"page": "cart"})
    assert "不是知识库证据" in block
    assert block.splitlines()[0].startswith("[当前页面上下文")


def test_empty_returns_empty_string():
    assert build_page_context_block({"unknown": "x"}) == ""
    assert build_page_context_block({}) == ""
    assert build_page_context_block(None) == ""


def test_non_dict_returns_empty_string():
    assert build_page_context_block("page=home") == ""
    assert build_page_context_block(["a"]) == ""


def test_none_and_empty_values_skipped():
    block = build_page_context_block({"page": None, "product_id": "", "order_id": "   "})
    assert block == ""


def test_nested_structures_skipped():
    block = build_page_context_block({"page": "home", "query": {"a": 1}, "product_id": ["P1"]})
    assert "page: home" in block
    assert "query" not in block
    assert "product_id" not in block


def test_value_truncated_at_max_len():
    long_name = "x" * (_MAX_VALUE_LEN + 50)
    block = build_page_context_block({"product_name": long_name})
    line = [l for l in block.splitlines() if l.startswith("- product_name:")][0]
    value = line.split(": ", 1)[1]
    assert value.endswith("…")
    assert len(value) == _MAX_VALUE_LEN + 1


def test_block_truncated_at_max_block_len():
    # 所有白名单键给足长文本 → 整块超过 800 被截断
    ctx = {key: "a" * _MAX_VALUE_LEN for key in _ALLOWED_KEYS}
    block = build_page_context_block(ctx)
    assert block.endswith("…（已截断）")
    assert len(block) <= _MAX_BLOCK_LEN + len("\n…（已截断）")


def test_output_order_follows_whitelist():
    ctx = {"query": "q", "order_id": "O1", "page": "orders", "product_id": "P1"}
    block = build_page_context_block(ctx)
    lines = block.splitlines()[1:]
    keys = [l.split(": ", 1)[0].lstrip("- ") for l in lines]
    assert keys == ["page", "product_id", "order_id", "query"]


def test_non_string_scalars_converted():
    block = build_page_context_block({"cart_count": 3, "member_level": "PLUS"})
    assert "- cart_count: 3" in block
    assert "- member_level: PLUS" in block
