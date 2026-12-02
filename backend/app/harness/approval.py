"""高风险工具审批（P6）：挂起节点与执行节点分离，杜绝 resume 重复执行。

为什么不能直接在 _call_tools 里 interrupt：
    LangGraph 的 ``interrupt()`` 在 resume 时会**从头重跑所在节点**。若把审批
    写在 _call_tools 内部，一次工具批里有两个高风险调用时，第二个中断的
    resume 会把第一个已批准的工具再执行一遍——对退款就是重复退款。

本模块配合图结构的两段式设计（三 agent 一致）：
    decide_tools → prepare_approval → await_approval ⇄（逐个）→ call_tools
    - ``prepare_approval``：只建审批单、写进 state（节点正常返回，状态落
      checkpoint），**不调用 interrupt**；
    - ``await_approval``：每次只处理一条未决审批，``interrupt()`` 挂起等待；
      resume 只重跑这一个节点，且它只做「读结果 + 回写状态」，没有副作用；
    - ``call_tools``：只按 state 里的审批结论执行，自身永不中断，因此永远不会
      因 resume 被重跑。

审批闭环：
    挂起后审批单落 ``approvals`` 表（pending）；后台 /approvals API 批准/拒绝后
    用 ``Command(resume={"approved": ..., "approval_id": ...})`` 驱动对应 agent
    的图继续；await_approval 收到结论后回写审批单并放行/降级。
"""

from __future__ import annotations

import json
from typing import Any

from langgraph.types import interrupt

from app.models.database import Approval, utcnow_naive
from app.models.engine import async_session_factory

# 高风险工具清单：执行前必须人工审批
# request_refund = 发起退款（真实副作用）。改址/承诺赔付目前无真实实现，
# 用注释占位，等有对应工具时加入即可。
HIGH_RISK_TOOLS: set[str] = {"request_refund"}


async def create_approval(
    *,
    conversation_id: int | None,
    thread_id: str,
    agent_name: str,
    tool_name: str,
    args: dict,
    reason: str,
) -> int:
    """落一条 pending 审批单，返回 approval id。

    由 prepare_approval 节点调用；该节点只执行一次（resume 不会重跑它），
    所以这里不需要按 thread/tool 去重——去重反而会把上一轮被忽略的旧单
    错认成这一轮的审批对象。
    """
    async with async_session_factory() as session:
        ap = Approval(
            conversation_id=conversation_id,
            thread_id=thread_id,
            agent_name=agent_name,
            tool_name=tool_name,
            args_json=json.dumps(args, ensure_ascii=False),
            reason=reason,
            status="pending",
        )
        session.add(ap)
        await session.commit()
        await session.refresh(ap)
        return ap.id


async def set_approval_status(approval_id: int, status: str) -> None:
    """回写审批单终态（approved / rejected）。"""
    from sqlalchemy import update

    async with async_session_factory() as session:
        await session.execute(
            update(Approval)
            .where(Approval.id == approval_id)
            .values(status=status, decided_at=utcnow_naive())
        )
        await session.commit()


async def wait_for_approval(item: dict[str, Any]) -> bool:
    """挂起等待单条审批结论，返回 True=批准。

    只在 await_approval 节点内调用；调用方保证「一次节点执行只调一次」，
    使 resume 的返回值能确定地对上这条审批。
    """
    decision = interrupt(
        {
            "tool": item.get("tool", ""),
            "args": item.get("args", {}),
            "approval_id": item.get("approval_id"),
            "reason": "high_risk_requires_approval",
            "display_name": item.get("display_name", ""),
        }
    )

    approved = bool(
        (decision or {}).get("approved", False) if isinstance(decision, dict) else False
    )
    approval_id = item.get("approval_id")
    if approval_id is not None:
        await set_approval_status(
            int(approval_id), "approved" if approved else "rejected"
        )
    return approved


def build_reject_result(tool_name: str, error: str = "") -> dict:
    """被拒绝时的降级工具结果（不执行工具，走固定话术）。"""
    return {
        "tool": tool_name,
        "success": False,
        "error": error or "该操作需人工确认后执行，已拒绝自动执行",
        "data": None,
        "rejected_by_approval": True,
    }
