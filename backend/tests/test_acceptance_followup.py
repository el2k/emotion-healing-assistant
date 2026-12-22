# -*- coding: utf-8 -*-
"""Codex 验收后续项：试点范围、降级用量、记忆开关与人数文案。"""
import asyncio
import json
from pathlib import Path

from app.config import settings
from app.services import chat_service, dialog_policy, llm_reply, llm_usage


def _token(client, phone):
    response = client.post("/api/auth/register", json={
        "phone": phone, "password": "pass123", "nickname": "验收返工",
    })
    if response.status_code == 409:
        response = client.post("/api/auth/login", json={"phone": phone, "password": "pass123"})
    return response.json()["token"]


def test_acceptance_pilot_whitelist_is_restored():
    assert settings.DIALOG_POLICY_PERSONAS == ["yui", "nuan"]
    assert settings.PERSONA_MEMORY_PERSONAS == ["yui", "nuan"]
    assert settings.PERSONA_DEMO_PERSONAS == ["yui", "nuan"]


def test_acceptance_hinata_keeps_original_third_turn_card(client):
    headers = {"Authorization": f"Bearer {_token(client, '13923000001')}"}
    sid = client.post("/api/chat/sessions", headers=headers,
                      json={"persona_id": "hinata"}).json()["id"]
    last = None
    for text in ("今天好难过", "今天好难过", "我还是很难过，什么都不想做"):
        last = client.post(f"/api/chat/sessions/{sid}/messages", headers=headers,
                           json={"content": text}).json()
    assert last["action"] and last["action"]["kind"] in ("exercise", "heal")
    assert last["action"].get("article_ref")


def test_acceptance_memory_read_switch_restores_legacy_context(client, monkeypatch):
    headers = {"Authorization": f"Bearer {_token(client, '13923000002')}"}
    sid = client.post("/api/chat/sessions", headers=headers,
                      json={"persona_id": "yui"}).json()["id"]
    captured = {}
    original_card = chat_service.profile_service.build_prompt_card
    original_wiki = chat_service.wiki_service.build_wiki_prompt

    def card(*args, **kwargs):
        captured["card"] = kwargs
        return original_card(*args, **kwargs)

    def wiki(*args, **kwargs):
        captured["wiki"] = kwargs
        return original_wiki(*args, **kwargs)

    monkeypatch.setattr(chat_service.profile_service, "build_prompt_card", card)
    monkeypatch.setattr(chat_service.wiki_service, "build_wiki_prompt", wiki)
    monkeypatch.setattr(settings, "PERSONA_MEMORY_READ_ENABLED", False)
    client.post(f"/api/chat/sessions/{sid}/messages", headers=headers,
                json={"content": "今天有点累"})
    assert captured["card"].get("include_topics") is True
    assert captured["wiki"].get("shared_only") is False


def test_acceptance_nonstream_degraded_preserves_model_usage(monkeypatch):
    policy, _ = dialog_policy.decide(
        text="别给我建议。", persona_id="yui", intent="倾诉", risks=[],
        emotion_type="悲伤", trajectory={"level": 1})

    async def fake_chat(*args, **kwargs):
        return "可以再说一点吗？", {"total_tokens": 17}

    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", fake_chat)
    reply, source, info = asyncio.run(llm_reply.generate(
        {"emotion_type": "悲伤", "polarity": "negative", "high_risk": []},
        "别给我建议。", persona_id="yui", policy=policy, model="test-model"))
    assert source == "template_degraded"
    assert info["model"] == "test-model"
    assert info["usage"]["total_tokens"] == 17


def test_acceptance_stream_degraded_done_preserves_model_usage(monkeypatch):
    policy, _ = dialog_policy.decide(
        text="别给我建议。", persona_id="yui", intent="倾诉", risks=[],
        emotion_type="悲伤", trajectory={"level": 1})

    async def fake_stream(*args, **kwargs):
        yield {"type": "delta", "text": "可以再说一点吗？"}
        yield {"type": "done", "content": "可以再说一点吗？", "usage": {"total_tokens": 17}}

    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", fake_stream)

    async def collect():
        return [event async for event in llm_reply.generate_stream(
            {"emotion_type": "悲伤", "polarity": "negative", "high_risk": []},
            "别给我建议。", persona_id="yui", policy=policy, model="test-model")]

    events = asyncio.run(collect())
    done = events[-1]
    assert done["source"] == "template_degraded"
    assert done["model"] == "test-model"
    assert done["usage"]["total_tokens"] == 17


def test_acceptance_pipeline_records_degraded_usage_once_per_channel(client, monkeypatch):
    headers = {"Authorization": f"Bearer {_token(client, '13923000003')}"}
    calls = []

    def record(db, uid, model, scene, usage, success=True, estimate_text=""):
        calls.append({"model": model, "scene": scene, "tokens": (usage or {}).get("total_tokens")})

    async def fake_generate(*args, **kwargs):
        return "我在听。", "template_degraded", {
            "model": "test-model", "usage": {"total_tokens": 17}, "messages": []}

    async def fake_stream(*args, **kwargs):
        yield {"type": "chunk", "content": "我在听。"}
        yield {"type": "done", "content": "我在听。", "source": "template_degraded",
               "model": "test-model", "usage": {"total_tokens": 17}, "messages": []}

    monkeypatch.setattr(llm_usage, "record", record)
    monkeypatch.setattr(chat_service.llm_reply, "generate", fake_generate)
    monkeypatch.setattr(chat_service.llm_reply, "generate_stream", fake_stream)
    sid = client.post("/api/chat/sessions", headers=headers,
                      json={"persona_id": "yui"}).json()["id"]
    client.post(f"/api/chat/sessions/{sid}/messages", headers=headers,
                json={"content": "别给我建议。"})
    with client.stream("POST", f"/api/chat/sessions/{sid}/messages/stream", headers=headers,
                       json={"content": "别给我建议。"}) as response:
        for line in response.iter_lines():
            if line.startswith("data: ") and json.loads(line[6:])["type"] == "done":
                break
    reply_calls = [call for call in calls if call["scene"] in ("reply", "reply_stream")]
    assert len(reply_calls) == 2
    assert {call["scene"] for call in reply_calls} == {"reply", "reply_stream"}
    assert all(call["tokens"] == 17 and call["model"] == "test-model" for call in reply_calls)


def test_acceptance_persona_count_wording_uses_sessions():
    source = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "views" / "Personas.vue").read_text(encoding="utf-8")
    assert "人在聊" not in source
    assert "次会话" in source
