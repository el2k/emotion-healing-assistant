# -*- coding: utf-8 -*-
"""D3：原创情境示范的覆盖、隔离、冲突跳过与提示词边界。"""
from app.config import settings
from app.database import SessionLocal
from app.models import PersonaEvent
from app.services import demonstration_service, dialog_policy, llm_reply


def test_twelve_original_demos_per_pilot_cover_six_behaviors():
    for persona_id in ("yui", "nuan"):
        rows = demonstration_service.list_demos(persona_id)
        assert len(rows) == 12
        assert {row["behavior"] for row in rows} >= {
            "listen", "repair", "chat", "celebrate", "help", "close",
        }
        ids = [row["id"] for row in rows]
        assert len(ids) == len(set(ids))
        for row in rows:
            assert row["persona_id"] == persona_id
            assert len(row["turns"]) >= 2


def test_retrieval_uses_persona_behavior_scene_and_switch(monkeypatch):
    policy, _ = dialog_policy.decide(
        text="我不需要建议，就想吐槽两句。", persona_id="yui", intent="求助",
        risks=[], emotion_type="愤怒", trajectory={"level": 2})
    rows = demonstration_service.retrieve(
        "yui", "listen", "我不需要建议，就想吐槽主管。", policy)
    assert rows and rows[0]["persona_id"] == "yui"
    assert rows[0]["behavior"] == "listen"
    assert "拒绝建议" in rows[0]["scene"] + "".join(rows[0]["tags"])
    other = demonstration_service.retrieve(
        "nuan", "listen", "我不需要建议，就想吐槽主管。", policy)
    assert other and other[0]["id"] != rows[0]["id"]
    monkeypatch.setattr(settings, "PERSONA_DEMO_ENABLED", False)
    assert demonstration_service.retrieve(
        "yui", "listen", "我不需要建议，就想吐槽主管。", policy) == []


def test_refusing_advice_alone_does_not_select_unrelated_stories():
    for pid in ("nuan", "yui"):
        text = "我的明信片几乎没人翻，先别给建议。"
        policy, _ = dialog_policy.decide(text=text, persona_id=pid, intent="求助",
                                         risks=[], emotion_type="低落", trajectory={})
        assert not demonstration_service.retrieve(pid, "listen", text, policy)


def test_demos_respect_current_policy_and_never_write_memory(client):
    policy, _ = dialog_policy.decide(
        text="我不需要建议，就想吐槽两句。", persona_id="nuan", intent="求助",
        risks=[], emotion_type="悲伤", trajectory={"level": 2})
    with SessionLocal() as db:
        before = db.query(PersonaEvent).count()
        rows = demonstration_service.retrieve(
            "nuan", "listen", "别给建议，也别问了。", policy, limit=2)
        after = db.query(PersonaEvent).count()
    assert before == after
    assert rows
    for row in rows:
        assert not row.get("allow_advice", False)
        assert not row.get("allow_question", False)
        for turn in row["turns"]:
            if turn["role"] == "assistant":
                assert "？" not in turn["content"] and "?" not in turn["content"]


def test_prompt_separates_memory_demos_and_knowledge():
    messages = llm_reply._build_messages(
        {"emotion_type": "中性", "high_risk": []}, "当前问题", [], "",
        "闲聊", "yui", persona_memory_text="REAL_MEMORY",
        demonstration_text="FICTIONAL_DEMO", knowledge_text="KB_ARTICLE")
    system_texts = [message["content"] for message in messages if message["role"] == "system"]
    assert any(text == "REAL_MEMORY" for text in system_texts)
    assert any(text == "FICTIONAL_DEMO" for text in system_texts)
    assert any(text == "KB_ARTICLE" for text in system_texts)
    assert system_texts.index("REAL_MEMORY") != system_texts.index("FICTIONAL_DEMO")


def test_nonpilot_roles_do_not_reuse_pilot_demos():
    policy, _ = dialog_policy.decide(
        text="我不需要建议，就想吐槽两句。", persona_id="hinata", intent="求助",
        risks=[], emotion_type="悲伤", trajectory={"level": 1})
    assert demonstration_service.retrieve(
        "hinata", "listen", "我不需要建议，就想吐槽主管。", policy) == []


def test_pipeline_injects_demo_and_single_switch_rolls_back(client, monkeypatch):
    from app.services import chat_service, llm_reply

    response = client.post("/api/auth/register", json={
        "phone": "13914000001", "password": "pass123", "nickname": "示范试点",
    })
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    sid = client.post("/api/chat/sessions", headers=headers,
                      json={"persona_id": "yui"}).json()["id"]
    captured = []
    original = llm_reply.generate

    async def capture(*args, **kwargs):
        captured.append(kwargs)
        return await original(*args, **kwargs)

    monkeypatch.setattr(chat_service.llm_reply, "generate", capture)
    client.post(f"/api/chat/sessions/{sid}/messages", headers=headers,
                json={"content": "我不需要建议，就想吐槽主管。"})
    assert "原创角色情境示范" in captured[-1]["demonstration_text"]
    assert "示范不是当前用户经历" in captured[-1]["demonstration_text"]

    monkeypatch.setattr(settings, "PERSONA_DEMO_ENABLED", False)
    client.post(f"/api/chat/sessions/{sid}/messages", headers=headers,
                json={"content": "我还是不需要建议，就想吐槽主管。"})
    assert captured[-1]["demonstration_text"] == ""
