"""流式事件队列（StreamHub / StreamEvent）单测，零外部依赖。"""

from __future__ import annotations

import json

import pytest

from app.harness.streaming import (
    EVENT_CITATION,
    EVENT_DONE,
    EVENT_ERROR,
    EVENT_HANDOFF,
    EVENT_NEEDS_APPROVAL,
    EVENT_STATUS,
    EVENT_TOKEN,
    EVENT_TOOL_RESULT,
    EVENT_TOOL_START,
    StreamEvent,
    StreamHub,
)


def test_event_constants_match_protocol():
    assert EVENT_STATUS == "status"
    assert EVENT_TOKEN == "token"
    assert EVENT_CITATION == "citation"
    assert EVENT_TOOL_START == "tool_start"
    assert EVENT_TOOL_RESULT == "tool_result"
    assert EVENT_NEEDS_APPROVAL == "needs_approval"
    assert EVENT_HANDOFF == "handoff"
    assert EVENT_DONE == "done"
    assert EVENT_ERROR == "error"


def test_to_sse_frame_format():
    ev = StreamEvent(type=EVENT_TOKEN, data={"content": "你好"}, seq=3)
    frame = ev.to_sse()
    assert frame.startswith("id: 3\nevent: token\n")
    assert frame.endswith("\n\n")
    lines = frame.rstrip("\n").split("\n")
    assert lines[0] == "id: 3"
    assert lines[1] == "event: token"
    assert lines[2].startswith("data: ")
    # 中文不转义（ensure_ascii=False）
    assert "你好" in lines[2]
    assert json.loads(lines[2][len("data: "):]) == {"content": "你好"}


def test_default_data_is_empty_dict():
    ev = StreamEvent(type=EVENT_DONE)
    assert ev.data == {}
    assert ev.seq == 0
    assert json.loads(ev.to_sse().split("data: ", 1)[1].strip()) == {}


@pytest.mark.asyncio
async def test_hub_open_emit_close_lifecycle():
    hub = StreamHub()
    assert hub.is_open("req-1") is False
    queue = hub.open("req-1")
    assert hub.is_open("req-1") is True

    hub.emit("req-1", EVENT_TOKEN, content="a")
    hub.emit("req-1", EVENT_TOKEN, content="b")
    hub.emit("req-1", EVENT_DONE, reply="ab")

    ev1 = await queue.get()
    ev2 = await queue.get()
    ev3 = await queue.get()
    assert [ev1.type, ev2.type, ev3.type] == [EVENT_TOKEN, EVENT_TOKEN, EVENT_DONE]
    assert [ev1.seq, ev2.seq, ev3.seq] == [1, 2, 3]
    assert ev1.data == {"content": "a"}
    assert ev3.data == {"reply": "ab"}

    hub.close("req-1")
    assert hub.is_open("req-1") is False
    sentinel = await queue.get()
    assert sentinel is None


@pytest.mark.asyncio
async def test_emit_unregistered_request_is_silent():
    hub = StreamHub()
    hub.emit("nope", EVENT_TOKEN, content="x")  # 不应抛异常
    hub.emit(None, EVENT_TOKEN, content="x")
    hub.close("nope")  # 不抛异常
    hub.close(None)
    assert hub.is_open("nope") is False


@pytest.mark.asyncio
async def test_seq_resets_per_request():
    hub = StreamHub()
    q1 = hub.open("a")
    q2 = hub.open("b")
    hub.emit("a", EVENT_STATUS, detail="x")
    hub.emit("b", EVENT_STATUS, detail="y")
    ev_a = await q1.get()
    ev_b = await q2.get()
    assert ev_a.seq == 1 and ev_b.seq == 1
    hub.close("a")
    hub.close("b")


@pytest.mark.asyncio
async def test_prebuilt_stream_event_is_emitted():
    hub = StreamHub()
    q = hub.open("r")
    hub.emit("r", EVENT_CITATION, chunk_id=7, score=0.9, rank=1)
    ev = await q.get()
    assert ev.type == EVENT_CITATION
    assert ev.data == {"chunk_id": 7, "score": 0.9, "rank": 1}
    hub.close("r")
