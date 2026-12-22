# -*- coding: utf-8 -*-
"""D2：角色共同经历的隔离、纠错、删除与开关测试。"""
from app.config import settings
from app.database import SessionLocal
from app.models import PersonaEvent
from app.services import persona_memory_service as memory


def _token(client, phone):
    response = client.post("/api/auth/register", json={
        "phone": phone, "password": "pass123", "nickname": "角色记忆",
    })
    if response.status_code == 409:
        response = client.post("/api/auth/login", json={"phone": phone, "password": "pass123"})
    return response.json()["token"]


def _session(client, headers, persona_id):
    return client.post("/api/chat/sessions", headers=headers,
                       json={"persona_id": persona_id}).json()["id"]


def _send(client, headers, session_id, text):
    response = client.post(f"/api/chat/sessions/{session_id}/messages", headers=headers,
                           json={"content": text})
    assert response.status_code == 200, response.text
    return response.json()


def test_persona_memory_isolated_by_persona_and_user(client):
    headers_a = {"Authorization": f"Bearer {_token(client, '13913000001')}"}
    headers_b = {"Authorization": f"Bearer {_token(client, '13913000002')}"}
    uid_a = client.get("/api/auth/me", headers=headers_a).json()["id"]
    uid_b = client.get("/api/auth/me", headers=headers_b).json()["id"]
    yui = _session(client, headers_a, "yui")
    _session(client, headers_a, "nuan")
    _session(client, headers_b, "yui")
    _send(client, headers_a, yui, "我明天要参加面试，有点紧张。")

    with SessionLocal() as db:
        own = memory.retrieve(db, uid_a, "yui", "面试后续")
        other_persona = memory.retrieve(db, uid_a, "nuan", "面试后续")
        other_user = memory.retrieve(db, uid_b, "yui", "面试后续")
        assert len(own) == 1
        assert own[0]["topic"] == "面试"
        assert own[0]["follow_up"] == "面试结果"
        assert other_persona == []
        assert other_user == []
        assert "面试" in memory.build_prompt(own)
        assert memory.build_prompt(other_persona) == ""


def test_cancellation_supersedes_old_event_without_fake_congratulation(client):
    headers = {"Authorization": f"Bearer {_token(client, '13913000003')}"}
    uid = client.get("/api/auth/me", headers=headers).json()["id"]
    sid = _session(client, headers, "yui")
    _send(client, headers, sid, "我明天要参加面试。")
    _send(client, headers, sid, "面试取消了，不用等我结果了。")

    with SessionLocal() as db:
        rows = (db.query(PersonaEvent).filter(PersonaEvent.user_id == uid,
                                              PersonaEvent.persona_id == "yui")
                .order_by(PersonaEvent.id).all())
        assert len(rows) == 2
        assert rows[0].status == "cancelled"
        active = memory.retrieve(db, uid, "yui", "面试怎么样")
        assert len(active) == 1
        assert "取消" in active[0]["fact"]
        assert active[0]["follow_up"] == ""
        prompt = memory.build_prompt(active)
        assert "即将参加面试" not in prompt


def test_memory_source_dedup_and_read_write_switches(client, monkeypatch):
    headers = {"Authorization": f"Bearer {_token(client, '13913000004')}"}
    uid = client.get("/api/auth/me", headers=headers).json()["id"]
    sid = _session(client, headers, "nuan")
    body = _send(client, headers, sid, "我明天要参加面试。")
    with SessionLocal() as db:
        from app.models import Message
        message = db.get(Message, body["user_message"]["id"])
        first = memory.record_from_message(db, uid, "nuan", sid, message)
        second = memory.record_from_message(db, uid, "nuan", sid, message)
        assert first is not None and second is not None and first.id == second.id
        assert db.query(PersonaEvent).filter(PersonaEvent.user_id == uid).count() == 1
        monkeypatch.setattr(settings, "PERSONA_MEMORY_READ_ENABLED", False)
        assert memory.retrieve(db, uid, "nuan", "面试") == []
        assert memory.delete_event(db, uid, first.event_id) is True
        monkeypatch.setattr(settings, "PERSONA_MEMORY_READ_ENABLED", True)
        monkeypatch.setattr(settings, "PERSONA_MEMORY_WRITE_ENABLED", False)
        assert memory.retrieve(db, uid, "nuan", "面试") == []


def test_event_delete_and_session_delete_work_with_memory_disabled(client, monkeypatch):
    headers = {"Authorization": f"Bearer {_token(client, '13913000005')}"}
    uid = client.get("/api/auth/me", headers=headers).json()["id"]
    sid = _session(client, headers, "yui")
    _send(client, headers, sid, "我明天要参加面试。")
    listed = client.get("/api/chat/persona-events?persona_id=yui", headers=headers)
    assert listed.status_code == 200, listed.text
    event_id = listed.json()["items"][0]["event_id"]
    monkeypatch.setattr(settings, "PERSONA_MEMORY_READ_ENABLED", False)
    monkeypatch.setattr(settings, "PERSONA_MEMORY_WRITE_ENABLED", False)
    deleted = client.delete(f"/api/chat/persona-events/{event_id}", headers=headers)
    assert deleted.status_code == 200, deleted.text

    sid2 = _session(client, headers, "yui")
    monkeypatch.setattr(settings, "PERSONA_MEMORY_WRITE_ENABLED", True)
    _send(client, headers, sid2, "我明天要参加面试。")
    monkeypatch.setattr(settings, "PERSONA_MEMORY_WRITE_ENABLED", False)
    assert client.delete(f"/api/chat/sessions/{sid2}", headers=headers).status_code == 200
    with SessionLocal() as db:
        assert db.query(PersonaEvent).filter(PersonaEvent.user_id == uid).count() == 0


def test_persona_memory_reaches_reply_without_leaking_to_other_persona(client, monkeypatch):
    from app.services import chat_service, llm_reply

    headers = {"Authorization": f"Bearer {_token(client, '13913000006')}"}
    yui = _session(client, headers, "yui")
    nuan = _session(client, headers, "nuan")
    captured = []
    original = llm_reply.generate

    async def capture(*args, **kwargs):
        captured.append(kwargs)
        return await original(*args, **kwargs)

    monkeypatch.setattr(chat_service.llm_reply, "generate", capture)
    _send(client, headers, yui, "我明天要参加面试。")
    _send(client, headers, yui, "面试后续怎么样")
    _send(client, headers, nuan, "面试后续怎么样")
    assert "即将参加面试" in captured[1]["persona_memory_text"]
    assert captured[2]["persona_memory_text"] == ""
    assert "面试" not in captured[2]["profile_text"]


def test_failed_turn_creates_neither_event_nor_charge(client, monkeypatch):
    from app.models import Message, PointsLedger
    from app.services import chat_service

    headers = {"Authorization": f"Bearer {_token(client, '13913000007')}"}
    uid = client.get("/api/auth/me", headers=headers).json()["id"]
    sid = _session(client, headers, "yui")
    before = client.get("/api/points/me", headers=headers).json()

    async def fail(*args, **kwargs):
        raise RuntimeError("模拟生成失败")

    monkeypatch.setattr(chat_service.llm_reply, "generate", fail)
    response = client.post(f"/api/chat/sessions/{sid}/messages", headers=headers,
                           json={"content": "我明天要参加面试。"})
    assert response.status_code == 500
    assert client.get("/api/points/me", headers=headers).json() == before
    with SessionLocal() as db:
        assert db.query(PersonaEvent).filter(PersonaEvent.user_id == uid).count() == 0
        assert db.query(Message).filter(Message.session_id == sid).count() == 0
        assert db.query(PointsLedger).filter(PointsLedger.user_id == uid,
                                             PointsLedger.reason == "chat").count() == 0


def test_shared_wiki_excludes_unconfirmed_role_private_events(client):
    from app.models import UserWikiEntry
    from app.services import wiki_service

    headers = {"Authorization": f"Bearer {_token(client, '13913000008')}"}
    uid = client.get("/api/auth/me", headers=headers).json()["id"]
    with SessionLocal() as db:
        db.add_all([
            UserWikiEntry(user_id=uid, category="目标计划", key="面试", value="柚子处的面试安排",
                          evidence="测试", source="llm", pinned=False),
            UserWikiEntry(user_id=uid, category="喜好偏好", key="饮料", value="喜欢无糖茶",
                          evidence="用户确认", source="user", pinned=True),
        ])
        db.commit()
        prompt = wiki_service.build_wiki_prompt(db, uid, shared_only=True)
        assert "面试" not in prompt
        assert "无糖茶" in prompt


def test_template_fallback_can_recall_memory_in_new_session(client):
    headers = {"Authorization": f"Bearer {_token(client, '13913000010')}"}
    first = _session(client, headers, "yui")
    _send(client, headers, first, "我明天要参加面试。")
    second = _session(client, headers, "yui")
    result = _send(client, headers, second, "换个会话接着聊。你还记得我明天的面试吗？")
    assert result["reply_source"] == "template"
    assert "面试" in result["reply"]["content"]
    assert result["flow"]["behavior"] != "crisis"


def test_account_cleanup_removes_persona_events(client):
    headers = {"Authorization": f"Bearer {_token(client, '13913000009')}"}
    uid = client.get("/api/auth/me", headers=headers).json()["id"]
    sid = _session(client, headers, "nuan")
    _send(client, headers, sid, "我明天要参加面试。")
    admin_login = client.post("/api/auth/login", json={
        "phone": "13800000000", "password": "admin123",
    })
    admin = {"Authorization": f"Bearer {admin_login.json()['token']}"}
    response = client.delete(f"/api/admin/users/{uid}", headers=admin)
    assert response.status_code == 200, response.text
    with SessionLocal() as db:
        assert db.query(PersonaEvent).filter(PersonaEvent.user_id == uid).count() == 0
