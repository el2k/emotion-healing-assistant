"""Offline tests: no provider, no reviewer scores, no held-out prompts."""
import asyncio

import pytest

from app import personas
from app.config import settings
from app.services import dialogue_engine, llm_reply, response_focus
from test_dialogue_engine_v3 import account, send, session
from test_role_trace import trace


def observe(*lines, pid="nuan"):
    return dialogue_engine.preview(pid, personas.get(pid)["rhythm"], lines)["results"][-1]


def test_six_roles_use_distinct_lenses_without_changing_permissions():
    roles = "nuan yui mama sister hinata zhongli".split()
    rows = [observe("我把谱子抄了又改了五遍，却说是随手写的。先别给建议。", pid=p) for p in roles]
    assert all(row["behavior"] == "listen" and not row["advice"] and not row["question"] for row in rows)
    assert all(row["response_focus"]["scene"] == "淡化投入" for row in rows)
    assert len({row["response_focus"]["focus"] for row in rows}) == 6
    assert all(len(row["context"]) < 460 for row in rows)


def test_lens_gate_and_opt_out(monkeypatch):
    no_effort = observe("我随手画了一张小卡片。")
    assert (no_effort["response_focus"] or {}).get("scene") != "淡化投入"
    assert observe("我想安静一会儿。")["response_focus"] is None
    assert observe("别叫我昵称，保持一点距离。")["response_focus"] is None
    monkeypatch.setattr(settings, "ROLE_FOCUS_ALL_ENABLED", False)
    assert observe("好消息！我拿到了录取通知。", pid="anime")["response_focus"] is None
    assert observe("我就是想让她高兴一次。")["behavior"] == "listen"
    assert observe("我感觉面试官应该对我印象不错。")["behavior"] == "listen"
    pending = "好消息！编辑来信说打算选用我写的那篇散文！"
    r = observe(pending)
    assert r["response_focus"]["scene"] == "尚未确定的好消息"
    assert r["fact_limits"] == ["pending"]
    monkeypatch.setattr(settings, "RESPONSE_FOCUS_ENABLED", False)
    r = observe(pending)
    assert r["response_focus"] is None and not r["fact_limits"]


def test_compare_focus_is_admin_only_and_does_not_write(client):
    role = personas.get("nuan")
    payload = {"markdown": personas.dump_persona_markdown(role), "compare_focus": True,
               "messages": ["我把歌词改了三遍，却说是随手写的。", "让我安静一会儿。"]}
    path = "/api/admin/prompts/persona/nuan/simulate"
    assert client.post(path, json=payload).status_code == 401
    token = client.post("/api/auth/login", json={"phone": "13800000000", "password": "admin123"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    before = personas.dump_markdown(personas.PERSONAS)
    res = client.post(path, json=payload, headers=headers)
    assert res.status_code == 200, res.text
    first, quiet = res.json()["results"]
    assert len({row["focus"] for row in first["comparison"]}) == 6
    assert all(not row["focus"] and row["move"] == "quiet" for row in quiet["comparison"])
    expanded = client.post(path, json={**payload, "compare_all": True}, headers=headers)
    assert expanded.status_code == 200
    first, quiet = expanded.json()["results"]
    assert first["comparison"][0]["id"] == role["id"]
    assert {row["id"] for row in first["comparison"]} == {p["id"] for p in personas.PERSONAS}
    assert all(not row["focus"] and row["move"] == "quiet" for row in quiet["comparison"])
    assert before == personas.dump_markdown(personas.PERSONAS)


def test_user_evidence_beats_prior_guesses():
    action = {"response_focus": {"scene": "日常分享"}}
    claim = "你想搬走是因为邻居装修。"
    reason = "是邻居装修的事。"
    assert response_focus.fact_revision(claim, action, "嗯，我想换房。",
                                        [{"role": "assistant", "content": reason}])
    assert not response_focus.fact_revision(claim, action, "嗯，我想换房。",
                                            [{"role": "user", "content": reason}])
    assert not response_focus.fact_revision("你已经买了。", {"fact_limits": ["pending"],
                                                        "mixed_certainty": True})


@pytest.mark.parametrize("cue,bad,good", [
    ("similar", "她一眼就认出了故乡。", "像她的故乡，难怪有共鸣。"),
    ("pending", "恭喜你，已经成交了！", "有人想买，真替你开心。"),
    ("uncertain", "你已经确定进入下一轮了。", "也许能进入下一轮。"),
    ("similar", "对方确认就是你画的原型。", "并没有认出原型。"),
])
def test_certainty_cues(cue, bad, good):
    action = {"fact_limits": [cue]}
    assert response_focus.fact_revision(bad, action)
    assert not response_focus.fact_revision(good, action)
    assert not response_focus.fact_revision(bad, {})


@pytest.mark.parametrize("stream", [False, True])
def test_rewrite_and_trace(client, monkeypatch, stream):
    calls = []
    draft = "她认出了自己的老家，已经下单了。"
    accepted = "你的画让她想起了家乡，真巧。"

    async def chat(messages, *, scene, **kwargs):
        if scene == "reply_revision":
            calls.append(scene)
            assert draft not in str(messages)
            return accepted, {"total_tokens": 91}
        if scene == "reply":
            return draft, {}
        return None, {}

    async def chunks(*args, **kwargs):
        yield {"type": "delta", "text": draft}
        yield {"type": "done", "content": draft, "usage": {}}

    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", chat)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", chunks)
    h = account(client, 71 + int(stream))
    result = send(client, h, session(client, h), "好消息！有人说这幅画像她的家乡，想买两张！", stream)
    assert result["reply"]["content"] == accepted
    assert calls == ["reply_revision"]
    nodes = trace(client, h, result)
    plan = nodes["DIALOG_FLOW"]["detail"]
    assert set(plan["fact_limits"]) == {"similar", "pending"}
    assert plan["response_focus"]["scene"] == "尚未确定的好消息"
    assert nodes["LLM_REPLY"]["detail"]["revision"]["accepted"]
    assert draft not in str(nodes)


def test_bad_stream_revision_is_not_emitted(monkeypatch):
    bad = "已经成交了！"
    calls = []
    async def stream(*args, **kwargs):
        yield {"type": "delta", "text": bad}
        yield {"type": "done", "content": bad, "usage": {}}
    async def fail(*args, **kwargs):
        calls.append(kwargs["scene"])
        return bad, {}
    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", stream)
    monkeypatch.setattr(llm_reply.llm_client, "chat", fail)
    async def collect():
        card = {"id": "nuan", "engine": 3, "move": "celebrate", "bank": "celebrate",
                "fact_limits": ["pending"]}
        return [e async for e in llm_reply.generate_stream(
            {"emotion_type": "喜悦"}, "有人想买。", policy={"behavior": "celebrate", "card": card})]
    events = asyncio.run(collect())
    assert calls == ["reply_revision"]
    assert bad not in str(events) and events[-1]["source"] == "template_degraded"
