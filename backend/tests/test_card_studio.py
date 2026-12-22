"""全库迁移、草稿预览和实际运行时的合同测试。"""
from app import personas
from app.config import settings
from app.services import demonstration_service, dialog_policy, llm_reply, role_card


def decide(pid, text, previous=None):
    decision, state = dialog_policy.decide(
        persona_id=pid, text=text, intent="倾诉", risks=[], emotion_type="悲伤",
        trajectory={}, previous_state=previous)
    role_card.plan(pid, text, previous, decision, state)
    return decision, state


def test_published_cards_and_policy():
    source = personas.get_prompt_source()["text"]
    items = [personas._normalize(row) for row in personas.parse_markdown(source)]
    assert personas.dump_markdown(items) == source
    assert len(items) == 30
    public = {x["id"]: x for x in personas.list_personas()}
    for p in items:
        pid = p["id"]
        assert p["greetings"] == public[pid]["greetings"]
        assert not {"examples", "boundary", "rhythm", "voice"} & public[pid].keys()
        prompt = personas.system_prompt(pid)
        assert "【口头禅" not in prompt and "30~90" not in prompt
        assert p["relationship"] in prompt and p["boundary"] in prompt
        assert "12356" in prompt and ("专业守则" in prompt) == bool(p.get("heal_target"))
        state = None
        for move in p["rhythm"] + p["rhythm"][1:2]:
            d, state = decide(pid, "今天很难过", state)
            assert d["card"]["version"] == 2 and d["card"]["move"] == move
            assert not d["allow_advice"] and not d["allow_question"]
        quiet, _ = decide(pid, "今天有点累，不太想说话。", state)
        assert quiet["card"]["move"] == "quiet"
        assert len(llm_reply._fallback(pid, {}, [], quiet)) <= 12
        for lines in p["voice"].values():
            assert len(lines) >= 2 and len(set(lines)) == len(lines)


def test_reported_silence_is_not_a_request():
    d, _ = decide("nuan", "小林不想说话，我很难过。")
    assert d["card"]["move"] == "reflect"
    assert decide("nuan", "我现在不太想说话。")[0]["card"]["move"] == "quiet"


def test_card_demo_scope_and_cooldown(monkeypatch):
    pid = "danheng"
    cue, reply = personas.get(pid)["examples"][0].split("｜")
    d, state = decide(pid, cue)
    def lookup(text):
        return demonstration_service.retrieve(pid, "listen", text, d)
    rows = lookup(cue)
    assert len(rows) == 1 and reply in demonstration_service.build_prompt(rows)
    assert not lookup(cue.replace("他", "我"))
    assert not lookup("今天刚到公司。")
    assert not role_card.select_demo(rows, d["card"], {"last_demo": rows[0]["id"]}, state)
    monkeypatch.setattr(settings, "PERSONA_DEMO_ENABLED", False)
    assert not lookup(cue)
    monkeypatch.setattr(settings, "ROLE_CARDS_ENABLED", False)
    assert "card" not in decide(pid, cue)[0]


def test_role_preview_and_hot_save(client, tmp_path, monkeypatch):
    # 所有写入只指向临时库，热重载后由 monkeypatch 恢复原对象。
    monkeypatch.setattr(personas, "PERSONAS", list(personas.PERSONAS))
    monkeypatch.setattr(personas, "_BY_ID", dict(personas._BY_ID))
    monkeypatch.setattr(personas, "PROMPTS_FILE", tmp_path / "personas.md")
    monkeypatch.setattr(personas, "PROMPTS_DIR", tmp_path)
    monkeypatch.setattr(personas, "HISTORY_DIR", tmp_path / "history")
    personas._write_file_atomic(personas.dump_markdown(personas.PERSONAS))
    token = client.post("/api/auth/login", json={"phone": "13800000000", "password": "admin123"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    path = "/api/admin/prompts/persona/danheng"
    before = personas.get("danheng")
    md = personas.dump_persona_markdown(before)
    edited = md.replace(before["boundary"], "只在草稿里").replace("  - notice", "  - reflect", 1)
    assert client.post(path + "/preview", json={"markdown": edited}).status_code == 401
    def preview(text):
        return client.post(path + "/preview", headers=headers, json={"markdown": text})
    assert "只在草稿里" in preview(edited).json()["system_prompt"]
    assert "只在草稿里" not in personas.system_prompt("danheng")
    assert not personas.list_prompt_backups()
    for bad in (md.replace("｜", "|", 1), md.replace("- boundary:", "- typo:"),
                md.replace("  - notice", "  - connect"), md + "- id: danheng",
                md.replace(before["greetings"][0], before["greetings"][1])):
        assert preview(bad).status_code == 400
        assert client.put(path + "/markdown", headers=headers, json={"markdown": bad}).status_code == 400
    saved = client.put(path + "/markdown", headers=headers, json={"markdown": edited})
    assert saved.status_code == 200
    assert decide("danheng", "我难过")[0]["card"]["move"] == "reflect"
    personas.restore_prompt_backup(saved.json()["backup"])
    assert decide("danheng", "我难过")[0]["card"]["move"] == "notice"


def test_nonpilot_respects_boundaries_over_tool_card(client):
    token = client.post("/api/auth/register", json={
        "phone": "13989761422", "password": "pass123", "nickname": "验收"}).json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    sid = client.post("/api/chat/sessions", headers=h, json={"persona_id": "hinata"}).json()["id"]
    for text in ("今天好难过", "我很难过，别给建议", "我还是很难过", "我还是很难过"):
        response = client.post(f"/api/chat/sessions/{sid}/messages", headers=h, json={"content": text}).json()
        assert response["flow"]["card_version"] == 2
        assert not response["action"]
