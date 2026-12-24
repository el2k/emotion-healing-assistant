# -*- coding: utf-8 -*-
"""D1：共享角色行为决策的多轮契约测试。"""
import json
from pathlib import Path

import pytest

from app import personas
from app.services.dialog_policy import decide


CASES = json.loads(
    (Path(__file__).resolve().parents[2] / "docs" / "dialogue-cases.json")
    .read_text(encoding="utf-8")
)


@pytest.mark.parametrize("persona_id", CASES["personas"])
@pytest.mark.parametrize("case", CASES["cases"], ids=lambda case: case["id"])
def test_dialogue_cases(persona_id, case):
    state = None
    recent_replies = []
    for turn in case["turns"]:
        given = turn["given"]
        decision, state = decide(
            text=turn["text"],
            persona_id=persona_id,
            intent=given["intent"],
            risks=["stub_high_risk"] if given["high_risk"] else [],
            emotion_type=given["emotion"],
            trajectory={"level": given["level"]},
            previous_state=state,
            recent_replies=recent_replies,
            image_only=False,
        )
        for key, expected in turn["expect"].items():
            assert decision.get(key) == expected, (
                f"{case['id']} / {persona_id} / {turn['text']} / {key}"
            )
        json.dumps(decision, ensure_ascii=False)
        json.dumps(state, ensure_ascii=False)
        recent_replies.append("上一轮助手回复")


@pytest.mark.parametrize("persona_id", [p["id"] for p in personas.list_personas()])
@pytest.mark.parametrize("case", CASES["cases"], ids=lambda case: case["id"])
def test_all_roles_share_core_behavior_contract(persona_id, case):
    state = None
    for turn in case["turns"]:
        given = turn["given"]
        decision, state = decide(
            text=turn["text"], persona_id=persona_id, intent=given["intent"],
            risks=["stub_high_risk"] if given["high_risk"] else [],
            emotion_type=given["emotion"], trajectory={"level": given["level"]},
            previous_state=state, recent_replies=[], image_only=False,
        )
        for key in ("behavior", "allow_advice", "allow_question", "kb", "action_kind"):
            if key in turn["expect"]:
                assert decision[key] == turn["expect"][key], (persona_id, case["id"], key)


def test_nonpilot_whitelist_rollback_keeps_legacy_action_card(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "DIALOG_POLICY_PERSONAS", ["yui", "nuan"])
    headers = {"Authorization": f"Bearer {_token(client, '13912000004')}"}
    sid = client.post("/api/chat/sessions", headers=headers,
                      json={"persona_id": "hinata"}).json()["id"]
    last = None
    for text in ("今天好难过", "今天好难过", "我还是很难过，什么都不想做"):
        last = client.post(f"/api/chat/sessions/{sid}/messages", headers=headers,
                           json={"content": text}).json()
    assert "behavior" not in last["flow"]
    assert last["action"] and last["action"]["kind"] in ("exercise", "heal")
    assert last["action"].get("article_ref")


def test_role_celebration_behavior_is_distinct():
    text = "成了！上次卡我三次的接口终于通了"
    yui, _ = decide(text=text, persona_id="yui", intent="分享", risks=[],
                    emotion_type="喜悦", trajectory={"level": 0})
    nuan, _ = decide(text=text, persona_id="nuan", intent="分享", risks=[],
                     emotion_type="喜悦", trajectory={"level": 0})
    assert yui["behavior"] == nuan["behavior"] == "celebrate"
    assert yui["persona_behavior"] == "playful_celebrate"
    assert nuan["persona_behavior"] == "quiet_celebrate"
    assert yui["motion"] == "clap"
    assert nuan["motion"] == "smile"


def test_repeated_questions_close_question_permission():
    decision, _ = decide(
        text="最近有点乱，想随便聊聊", persona_id="yui", intent="闲聊", risks=[],
        emotion_type="中性", trajectory={"level": 0},
        recent_replies=["发生什么了？", "那你现在怎么想？"],
    )
    assert decision["allow_question"] is False


def _token(client, phone):
    response = client.post("/api/auth/register", json={
        "phone": phone, "password": "pass123", "nickname": "决策试点",
    })
    if response.status_code == 409:
        response = client.post("/api/auth/login", json={"phone": phone, "password": "pass123"})
    return response.json()["token"]


def test_pipeline_persists_policy_and_never_calls_retrieval_for_listen(client, monkeypatch):
    from app.database import SessionLocal
    from app.models import Message
    from app.services import knowledge_retrieval

    def forbidden_retrieve(*args, **kwargs):
        raise AssertionError("倾听轮次不应调用知识检索")

    monkeypatch.setattr(knowledge_retrieval, "retrieve", forbidden_retrieve)
    headers = {"Authorization": f"Bearer {_token(client, '13912000001')}"}
    sid = client.post("/api/chat/sessions", headers=headers,
                      json={"persona_id": "yui"}).json()["id"]
    response = client.post(f"/api/chat/sessions/{sid}/messages", headers=headers,
                           json={"content": "我不需要建议，就想吐槽两句。"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["flow"]["behavior"] == "listen"
    assert body["action"] is None
    assert "？" not in body["reply"]["content"] and "?" not in body["reply"]["content"]

    with SessionLocal() as db:
        assistant = (db.query(Message).filter(Message.session_id == sid, Message.role == "assistant")
                     .order_by(Message.id.desc()).first())
        detail = json.loads(assistant.detail)
        assert detail["policy_state"]["advice_preference"] == "declined"
        assert detail["flow"]["behavior"] == "listen"
    history = client.get(f"/api/chat/sessions/{sid}/messages", headers=headers).json()
    assert history[-1]["flow"]["behavior"] == "listen"
    assert "policy_state" not in history[-1]


def test_policy_state_is_isolated_between_sessions(client):
    headers = {"Authorization": f"Bearer {_token(client, '13912000002')}"}
    first = client.post("/api/chat/sessions", headers=headers,
                        json={"persona_id": "nuan"}).json()["id"]
    second = client.post("/api/chat/sessions", headers=headers,
                         json={"persona_id": "nuan"}).json()["id"]
    declined = client.post(f"/api/chat/sessions/{first}/messages", headers=headers,
                           json={"content": "别给建议，也别问了。"}).json()
    helped = client.post(f"/api/chat/sessions/{second}/messages", headers=headers,
                         json={"content": "请给我一句能回同事的话，别再反问我。"}).json()
    assert declined["flow"]["behavior"] == "listen"
    assert helped["flow"]["behavior"] == "help"
    assert helped["flow"]["allow_question"] is False


def test_sse_meta_done_and_history_share_policy(client):
    headers = {"Authorization": f"Bearer {_token(client, '13912000003')}"}
    sid = client.post("/api/chat/sessions", headers=headers,
                      json={"persona_id": "yui"}).json()["id"]
    events = []
    with client.stream("POST", f"/api/chat/sessions/{sid}/messages/stream", headers=headers,
                       json={"content": "我不需要建议，就想吐槽两句。"}) as response:
        assert response.status_code == 200
        for line in response.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
                if events[-1]["type"] == "done":
                    break
    meta = next(event for event in events if event["type"] == "meta")
    done = next(event for event in events if event["type"] == "done")
    assert meta["flow"]["behavior"] == "listen"
    assert meta["action"] is None
    assert done["reply_source"] == "template"
    history = client.get(f"/api/chat/sessions/{sid}/messages", headers=headers).json()
    assert history[-1]["content"] == done["reply"]["content"]
    assert history[-1]["flow"]["behavior"] == meta["flow"]["behavior"]


def test_nonstream_and_stream_reject_policy_violating_model_text(monkeypatch):
    import asyncio
    from app.services import llm_reply

    policy, _ = decide(text="我不需要建议，就想吐槽两句。", persona_id="yui", intent="求助",
                       risks=[], emotion_type="悲伤", trajectory={"level": 2})
    emotion = {"emotion_type": "悲伤", "polarity": "negative", "high_risk": []}

    async def bad_chat(*args, **kwargs):
        return "你可以试试深呼吸，好吗？", {"total_tokens": 8}

    async def bad_stream(*args, **kwargs):
        yield {"type": "delta", "text": "你可以"}
        yield {"type": "delta", "text": "试试深呼吸，好吗？"}
        yield {"type": "done", "content": "你可以试试深呼吸，好吗？", "usage": {}}

    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", bad_chat)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", bad_stream)
    text, source, _ = asyncio.run(llm_reply.generate(
        emotion, "我不需要建议，就想吐槽两句。", persona_id="yui", policy=policy))
    assert source == "template_degraded"
    assert "深呼吸" not in text and "？" not in text and "?" not in text

    async def collect_stream():
        return [event async for event in llm_reply.generate_stream(
            emotion, "我不需要建议，就想吐槽两句。", persona_id="yui", policy=policy)]

    events = asyncio.run(collect_stream())
    chunks = [event for event in events if event["type"] in ("chunk", "replace")]
    done = events[-1]
    assert len(chunks) == 1, "受限轮次应先缓冲，不能提前发出违规片段"
    assert all("深呼吸" not in event["content"] for event in chunks)
    assert chunks[0]["content"] == done["content"]
    assert done["source"] == "template_degraded"


def test_guard_distinguishes_negation_and_rhetorical_questions():
    from app.services.llm_reply import _policy_violation

    listen, _ = decide(text="别给建议，也别问了", persona_id="yui", intent="求助",
                       risks=[], emotion_type="悲伤", trajectory={"level": 1})
    assert listen["effective_intent"] == "倾诉"
    assert _policy_violation("今天不急着想办法，我先听你说。", listen) == ""
    assert _policy_violation("你可以试试深呼吸，好吗？", listen) != ""
    assert _policy_violation("你现在是不是很难受？", listen) != ""

    switch, _ = decide(text="换个话题吧，讲个笑话。", persona_id="nuan", intent="闲聊",
                       risks=[], emotion_type="中性", trajectory={"level": 0})
    assert _policy_violation("为什么小猫最会写代码？因为它总是喵喵调试。", switch) == ""
    assert _policy_violation("为什么你还不开心？", switch) != ""


def test_unrestricted_stream_partial_failure_replaces_with_done_text(monkeypatch):
    import asyncio
    from app.services import llm_reply

    policy, _ = decide(text="我最近很焦虑，怎么办", persona_id="nuan", intent="求助",
                       risks=[], emotion_type="焦虑", trajectory={"level": 1})
    assert policy["allow_question"] is True and policy["allow_advice"] is True
    emotion = {"emotion_type": "焦虑", "polarity": "negative", "high_risk": []}

    async def failing_stream(*args, **kwargs):
        yield {"type": "delta", "text": "已经发出的临时片段"}
        raise llm_reply.llm_client.LLMError("模拟断流")

    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", failing_stream)

    async def collect():
        return [event async for event in llm_reply.generate_stream(
            emotion, "我最近很焦虑，怎么办", persona_id="nuan", policy=policy)]

    events = asyncio.run(collect())
    assert events[0]["type"] == "chunk"
    assert events[1]["type"] == "replace"
    assert events[1]["content"] == events[-1]["content"]
    assert events[-1]["source"] == "template_degraded"
