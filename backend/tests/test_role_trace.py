"""Ordinary and streaming trace records use the same decision and ownership."""
import json
import time

from test_dialogue_engine_v3 import account, send, session
from app.services import llm_reply
from app.services.tracer import _json_compact


def trace(client, h, result):
    endpoint = "/api/chat/trace/" + result["reply"]["trace_id"]
    for _ in range(50):
        res = client.get(endpoint, headers=h)
        if res.status_code == 200:
            data = res.json()
            assert data["message_id"] == result["reply"]["id"]
            return {n["node_key"]: n for n in data["nodes"]}
        time.sleep(.025)
    raise AssertionError("Trace missing")


def test_trace_decisions_and_access(client):
    h, other = account(client, 30), account(client, 31)
    first = send(client, h, session(client, h), "记住，叫我小鹿", True)
    nodes = trace(client, h, first)
    assert nodes["PERSIST"]["output"]["memory_write"] == "saved"
    assert nodes["LLM_REPLY"]["detail"]["route"] == "preference"
    assert nodes["ROLE_MEMORY"]["output"]["skipped"] == "save_request"
    assert client.get("/api/chat/trace/" + first["reply"]["trace_id"], headers=other).status_code == 404
    nodes = trace(client, h, send(client, h, session(client, h), "还记得怎么称呼我吗？"))
    assert nodes["ROLE_MEMORY"]["output"]["preferences"] == 1
    assert nodes["ROLE_DEMO"]["output"]["count"] == 0
    assert "小鹿" not in str(nodes["ROLE_MEMORY"])
    nodes = trace(client, h, send(client, h, session(client, h), "我想一个人待着。"))
    detail = nodes["DIALOG_FLOW"]["detail"]
    assert detail["engine"] == 3 and detail["move"] == "quiet" and not detail["allow_question"]
    assert nodes["SEMANTIC"]["output"]["silence"]
    assert nodes["LLM_REPLY"]["detail"]["route"] == "quiet"


def test_trace_revision(client, monkeypatch):
    h = account(client, 32)
    async def fake_chat(messages, *, scene, **kwargs):
        if scene == "reply_revision":
            return "我在会前提过相关风险。", {"total_tokens": 82}
        if scene == "reply":
            return "这是我的失误，我会补交材料。", {"total_tokens": 123}
        return None, {}
    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", fake_chat)
    nodes = trace(client, h, send(client, h, session(client, h), "我提醒过风险。帮我写一句回复。"))
    detail = nodes["LLM_REPLY"]["detail"]
    assert detail["revision"]["accepted"] and detail["revision"]["tokens"] == 82
    assert detail["tokens"] == 123
    assert "补交材料" not in str(nodes)


def test_long_prompt_retains_structure():
    raw = _json_compact({"messages": [{"role": "user", "content": "正文" * 5200}]})
    assert len(raw) <= 6000
    data = json.loads(raw)
    assert data["truncated"] and data["messages"][0]["role"] == "user"
