"""Offline release contract for every built-in card and the actual chat routes."""
import pytest

from app import personas
from app.config import settings
from app.services import dialogue_engine, llm_reply, response_focus, turn_plan
from test_dialogue_engine_v3 import account, send, session
from test_role_trace import trace
from test_round7_context import plan


DRAFT = [
    "帮我给场馆写条微信，想问问上周二预订的场地能不能取消。",
    "我记错了，是上周三，不是周二。改成商量的语气。",
    "你在消息末尾替我问一句，请他确认费用由谁承担，别替我认定。",
]
VALID = [
    "您好，请问上周二预订的场地可以取消吗？",
    "您好，想商量一下，上周三预订的场地能否取消？",
    "您好，想商量一下，上周三预订的场地能否取消？烦请确认费用由谁承担。",
]


def test_complete_scope_and_rollback(monkeypatch):
    roles = response_focus.active_roles()
    assert set(roles) == {p["id"] for p in personas.PERSONAS}
    assert len(roles) == len(set(roles)) == 30
    assert len({response_focus.voice(pid) for pid in roles} - {""}) == 30
    assert len({response_focus.approach(pid, "help") for pid in roles} - {""}) == 30
    assert not turn_plan.enabled("unknown")
    monkeypatch.setattr(settings, "ROLE_FOCUS_ALL_ENABLED", False)
    assert response_focus.active_roles() == response_focus.comparison_roles()
    assert not turn_plan.enabled("anime") and not response_focus.voice("anime")


@pytest.mark.parametrize("pid", [p["id"] for p in personas.PERSONAS])
def test_every_role_respects_task_and_permissions(pid):
    assert turn_plan.enabled(pid)
    def preview(lines):
        return dialogue_engine.preview(pid, personas.get(pid)["rhythm"], lines)["results"]
    turns = preview(DRAFT)
    for row in turns:
        assert row["recipient_draft"] and row["delivery"] == "draft"
        assert not row["question"] and not row["kb"] and not row["approach"]
    assert not turns[-1]["advice"]
    first, next_, last = preview(["先别帮我写什么，我没想好。", "你替我起一封给教练的邮件。", "再改一下，周五只能线上参加。"])
    assert not first["recipient_draft"] and next_["recipient_draft"] and last["recipient_draft"]
    progress, quiet = preview(["好消息！我拿到了录取通知。", "让我静一静。"])
    assert progress["response_focus"] and not progress["advice"]
    assert quiet["move"] == "quiet" and quiet["response_focus"] is None


@pytest.mark.parametrize("msg", [
    "先别帮我写了，听我说就行。", "不用改了。", "我刚才记错了，是周六。",
    "他说「改成周六」。", "我朋友帮我写了邮件。", "让我静一静。", "换个话题，改成说电影吧。",
])
def test_edit_cannot_survive_a_stop_or_start_from_a_quote(msg):
    previous = plan(DRAFT[0])[2]
    _, d, state, _ = plan(msg, prior=previous)
    assert not d["recipient_draft"] and "draft_role" not in state
    assert not plan("再改一下。", prior=state)[1]["recipient_draft"]
    assert not plan("再改一下。", prior=previous, pid="anime")[1]["recipient_draft"]


@pytest.mark.parametrize("stream", [True, False])
def test_live_chat_plan_matches_simulation_without_provider(client, monkeypatch, stream):
    h = account(client, 983 + int(stream))
    sid = session(client, h, "anime")
    index = 0

    async def chat(messages, *, scene, **kwargs):
        return (VALID[index], {}) if scene == "reply" else (None, {})

    async def chunks(messages, **kwargs):
        yield {"type": "delta", "text": VALID[index]}
        yield {"type": "done", "content": VALID[index], "usage": {}}

    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", chat)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", chunks)
    for index, msg in enumerate(DRAFT):
        result = send(client, h, sid, msg, stream)
        flow = trace(client, h, result)["DIALOG_FLOW"]["detail"]
        assert flow["delivery"] == "draft" and flow["recipient_draft"]
        assert result["reply"]["content"] == VALID[index]


def test_drafts_do_not_invent_work_or_receipts():
    d = plan("帮我给同事写条消息，说明我在请假。")[1]
    for text in ["工作已经做好交接。", "单子上有费用明细。", "不会影响进度。"]:
        assert llm_reply._needs_revision(text, d, [], "我需要请假。")
    assert not llm_reply._needs_revision("工作已经做好交接。", d, [], "工作已经做好交接。")
    assert "正文" in llm_reply._fallback("nuan", {}, [], d)
