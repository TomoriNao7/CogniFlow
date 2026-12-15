"""方案甲：客户端页面上下文注入。

客户端随 ``ChatRequest.context`` 传入当前页面与业务实体（页面来源、商品 ID、
订单号、会员等级等），前端把它写进对话请求；后端在这里把它格式化成一条
**背景 system 消息**，追加在会话消息之后、生成之前。

设计边界（写代码前先定死）：
1. **不是检索证据**：不进 ``retrieved_docs``、不进 Answer Verify 的 contexts，
   不能被回答引用；它只让模型知道「用户现在在看什么页面」，避免答非所问。
2. **只取白名单键**：``page`` / ``product_id`` / ``order_id`` / ``member_level`` /
   ``query``（页面搜索词）等，防止客户端塞入任意长文本撑爆上下文。
3. **单值转字符串并截断**：每项最长 :data:`_MAX_VALUE_LEN`，整块最长
   :data:`_MAX_BLOCK_LEN`，超长直接截断并注明。
"""

from __future__ import annotations

from typing import Any

# 只接受这些页面上下文键（其余键忽略，防止上下文被任意注入）
_ALLOWED_KEYS: tuple[str, ...] = (
    "page",
    "product_id",
    "product_name",
    "order_id",
    "member_level",
    "cart_count",
    "query",
)

# 单个字段的最大长度
_MAX_VALUE_LEN = 120
# 整块文本的最大长度
_MAX_BLOCK_LEN = 800


def build_page_context_block(context: dict[str, Any] | None) -> str:
    """把客户端页面上下文拼成一条 system 消息文本；无有效内容返回空串。

    输出示例::

        [当前页面上下文（来自客户端页面，仅作背景参考，不是知识库证据）]
        - page: product_detail
        - product_id: P1001
        - product_name: iPhone 15 Pro

    模型用这段背景理解用户指代（「这个」「它」），但任何事实性回答仍必须
    来自检索/工具结果，不能把这里的字段当作官方口径复述。
    """
    if not context or not isinstance(context, dict):
        return ""

    lines: list[str] = []
    for key in _ALLOWED_KEYS:
        if key not in context:
            continue
        raw = context.get(key)
        if raw is None:
            continue
        if isinstance(raw, (dict, list)):
            # 白名单里只应是标量；嵌套结构直接跳过，不展开
            continue
        value = str(raw).strip()
        if not value:
            continue
        if len(value) > _MAX_VALUE_LEN:
            value = value[:_MAX_VALUE_LEN] + "…"
        lines.append(f"- {key}: {value}")

    if not lines:
        return ""

    header = "[当前页面上下文（来自客户端页面，仅作背景参考，不是知识库证据）]"
    block = header + "\n" + "\n".join(lines)
    if len(block) > _MAX_BLOCK_LEN:
        block = block[:_MAX_BLOCK_LEN] + "\n…（已截断）"
    return block
