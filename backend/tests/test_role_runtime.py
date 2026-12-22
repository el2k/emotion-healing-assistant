"""角色状态、口头禅与供应商协议的独立回归。"""
import asyncio
import json

import pytest

from app.config import settings
from app.services import dialog_policy, llm_client, llm_reply, role_card


def test_pool_preview_and_idempotent_import(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.models import LLMModel
    from app.services.llm_models import MODEL_SEED_PATH, resolve_model
    from apply_model_pool import sync

    engine = create_engine("sqlite://")
    LLMModel.__table__.create(engine)
    with Session(engine) as db:
        db.add(LLMModel(model_id="qwen-plus", enabled=True, is_default=True))
        db.add(LLMModel(model_id="local-custom", enabled=False, free_quota_tokens=123))
        db.commit()
        changes = sync(db, MODEL_SEED_PATH)
        assert "qwen-plus" in changes and resolve_model(db) == "qwen-plus"
        assert sync(db, MODEL_SEED_PATH, apply=True) == changes
        assert sync(db, MODEL_SEED_PATH) == []
        assert resolve_model(db, "qwen-plus", "qwen-flash") == "qwen4-max"
        assert resolve_model(db, None, "kimi-k3.1-pro") == "kimi-k3.1-pro"
        assert db.query(LLMModel).filter_by(model_id="local-custom").one().free_quota_tokens == 123
        bad = tmp_path / "bad.json"
        bad.write_text("[]", encoding="utf8")
        with pytest.raises(ValueError):
            sync(db, bad, apply=True)
        assert resolve_model(db) == "qwen4-max"
    engine.dispose()


@pytest.mark.parametrize("text,act,expected", [
    ("我今天买了车票。", "chat", "chat"),
    ("我刚才其实在说反话。", "celebrate", "repair"),
    ("别教我怎么处理，我只想吐槽。", "help", "listen"),
    ("别问了，我现在愿意听办法。", "listen", "help"),
    ("你先别换话题。", "listen", "listen"),
    ("我准备睡了。", "close", "close"),
    ("我想静静。", "help", "listen"),
    ("我没什么想说的。", "invalid", "listen"),
    ("我今天有件事。", "help", "listen"),
])
def test_semantic_boundaries(text, act, expected):
    d, _ = dialog_policy.decide(text=text, persona_id="nuan", intent="倾诉", risks=[],
                                emotion_type="中性", trajectory={}, dialogue_act=act)
    assert d["behavior"] == expected
    if expected != "help":
        assert not d["allow_advice"] and not d["kb"]
    if "别问" in text:
        assert not d["allow_question"]


def test_night_greeting():
    d, state = dialog_policy.decide(text="晚安", persona_id="nuan", intent="闲聊",
                                    risks=[], emotion_type="中性", trajectory={})
    role_card.plan("nuan", "晚安", None, d, state)
    assert "晚安" in role_card.direction(d["card"], [])
    recent = []
    for _ in range(4):
        reply = role_card.fallback(d["card"], recent, lambda _: False)
        assert "晚安" in reply and reply not in recent
        recent.append(reply)


def test_detail_after_disappointment_is_not_a_new_celebration():
    args = dict(persona_id="nuan", intent="分享", emotion_type="喜悦", risks=[], trajectory={},
                previous_state={"last_behavior": "listen"})
    decision, _ = dialog_policy.decide(text="我最在意的是那张手绘地图，画了一个星期。", **args)
    assert decision["behavior"] == "listen"
    result, _ = dialog_policy.decide(text="好消息！我最在意的面试通过啦！", **args)
    assert result["behavior"] == "celebrate"


@pytest.mark.parametrize("model", [
    "qwen4-max", "qwen4-35b-a3b", "deepseek-v4.1-flash-1214", "kimi-k3.1-pro", "glm-5.4",
])
def test_provider_payload(model, monkeypatch):
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    for stream in [True, False]:
        body = llm_client._payload(model, [], 0.75, stream)
        assert body.get("stream", False) is stream
        if model in {"kimi-k3.1-pro", "glm-5.4"}:
            assert "temperature" not in body and "enable_thinking" not in body
        else:
            assert body["enable_thinking"] is False
            assert body["temperature"] == 0.75
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://example.org/v1")
    assert llm_client._payload(model, [], 0.75, False) == {
        "model": model, "messages": [], "temperature": 0.75}


def test_card_turns_across_transports(client):
    token = client.post("/api/auth/register", json={
        "phone": "13989761122", "password": "pass123", "nickname": "卡片验证"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    for pid, moves in [("nuan", ["reflect", "space"]), ("yui", ["side", "notice"])]:
        def create():
            sid = client.post("/api/chat/sessions", headers=headers, json={"persona_id": pid}).json()["id"]
            return f"/api/chat/sessions/{sid}/messages"

        url = create()
        def turn(path, text):
            return client.post(path, headers=headers, json={"content": text}).json()
        first = turn(url, "我今天好难过")
        assert first["flow"]["role_move"] == moves[0]
        response = client.post(url + "/stream", headers=headers, json={"content": "还是很难过"})
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        assert events[0]["flow"]["role_move"] == moves[1]
        assert events[-1]["reply"]["content"] != first["reply"]["content"]
        assert turn(create(), "还是很难过")["flow"]["role_move"] == moves[0]
        quiet = turn(url, "现在只想静一静")
        assert quiet["flow"]["role_move"] == "quiet"
        assert quiet["flow"]["motion"] == "still"
        assert len(quiet["reply"]["content"]) <= 12
        assert turn(url, "帮我写一句道歉的话")["flow"]["behavior"] == "help"


@pytest.mark.parametrize("pid,risks,image", [
    ("yui", ["high"], False), ("nuan", [], True), ("missing", [], False), ("hinata", ["high"], False)])
def test_card_scope(pid, risks, image):
    d, state = dialog_policy.decide(text="静一静", persona_id=pid, intent="倾诉",
                                    risks=risks, emotion_type="悲伤", trajectory={}, image_only=image)
    role_card.plan(pid, "静一静", None, d, state)
    assert "card" not in d
    assert "listen_turn" not in state


def test_signature_edit_and_repeat_fallback(monkeypatch):
    recent = ["我在呢，慢慢说。"]
    card = {"id": "nuan", "bank": "continued", "move": "notice"}
    assert role_card.edit_repetition("我在呢，慢慢说，难怪今天这么难熬。", card, recent) == "难怪今天这么难熬。"
    assert role_card.edit_repetition("我在呢喃的歌里听到你。", card, recent) == "我在呢喃的歌里听到你。"
    assert role_card.select_demo([{"id": "a"}, {"id": "b"}], card, {"last_demo": "a"}, {}) == [{"id": "b"}]
    async def chat(*args, **kwargs):
        return recent[0], {"total_tokens": 11}

    async def stream(*args, **kwargs):
        yield {"type": "delta", "text": recent[0]}
        yield {"type": "done", "content": recent[0], "usage": {"total_tokens": 11}}

    monkeypatch.setattr(llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_client, "chat", chat)
    monkeypatch.setattr(llm_client, "chat_stream", stream)

    async def run():
        args = dict(emotion={"emotion_type": "悲伤"}, persona_id="nuan", recent_replies=recent,
                    policy={"behavior": "listen", "allow_question": False, "allow_advice": False, "card": card})
        text, source, extra = await llm_reply.generate(**args)
        assert text not in recent and source == "template_degraded"
        assert extra["usage"]["total_tokens"] == 11
        events = [x async for x in llm_reply.generate_stream(**args)]
        assert "".join(x["content"] for x in events[:-1]) == events[-1]["content"]
        assert events[-1]["content"] not in recent and events[-1]["usage"]["total_tokens"] == 11
    asyncio.run(run())
