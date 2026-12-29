"""Offline tests for role-specific decisions and one shared recovery budget."""
import pytest

from app import personas
from app.services import dialogue_engine, llm_reply, response_focus
from test_round7_context import plan
from test_dialogue_engine_v3 import account, send, session
from test_role_trace import trace


@pytest.mark.parametrize("msg,kind,allowed", [
    ("我想学法语，但有点怕发音太难。", "weighing", False),
    ("我就想吐槽一下，别给我建议。", "listen", False),
    ("你帮我想想怎么办。", "help", True),
    ("我刚才说错了，集合改到周四。", "self_correction", False),
])
def test_distinct_approach_without_changing_permissions(msg, kind, allowed):
    choices = set()
    for pid in response_focus.comparison_roles():
        _, d, _, ctx = plan(msg, pid=pid)
        a = d["card"]["approach"]
        assert a["kind"] == kind and d["allow_advice"] is allowed
        assert ctx.count(a["instruction"]) == 1
        assert not d["card"].get("response_focus")
        choices.add(a["instruction"])
    assert len(choices) == 6


@pytest.mark.parametrize("msg", ["请保持一点距离。", "我想静一静。", "帮我写一句请柬。",
                                  "你记得我的称呼吗？", "晚安。"])
def test_specific_tasks_keep_priority(msg):
    assert not plan(msg)[1]["card"].get("approach")


def test_descriptive_phrase_does_not_clear_later_advice():
    policy = plan("我想学摄影，又怕学不会。")[1]
    for text in ["你想试试的念头还在。", "你想试试，又怕学不会。"]:
        assert not llm_reply._policy_violation(text, policy)
        assert llm_reply._policy_violation(text+"你先买个相机。", policy) == "advice_not_allowed"


def test_sharing_does_not_fallback_to_celebration():
    for pid in response_focus.comparison_roles():
        _, d, _, _ = plan("下班路过车站，看到有人在拍照。", pid=pid)
        assert d["card"]["delivery"] == "observation"
        line = llm_reply._fallback(pid, {"polarity":"positive"}, [], d)
        assert line not in personas.get(pid)["voice"]["pos"]
        assert line != llm_reply._fallback(pid, {"polarity":"positive"}, [line], d)


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("success", [False, True])
def test_one_retry_reuses_plan_and_never_exposes_invalid_drafts(client, monkeypatch, stream, success):
    h = account(client, 850 + int(stream) + 2*int(success))
    invalid = "先买好所有材料。"
    valid = "喜欢做东西，心里又有点没底。"
    msg = "我想学做陶器，又怕时间不够。"
    seen = []
    async def chat(messages, *, scene, **kwargs):
        if scene == "reply_revision":
            seen.append(scene)
            assert invalid not in str(messages)
            return (valid if success else invalid), {"total_tokens":33}
        return (invalid, {}) if scene == "reply" else (None, {})
    async def chunks(messages, **kwargs):
        yield {"type":"delta","text":invalid}
        yield {"type":"done","content":invalid,"usage":{}}
    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", chat)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", chunks)
    result = send(client, h, session(client, h), msg, stream)
    nodes = trace(client, h, result)
    assert invalid not in str(result)
    assert (result["reply"]["content"] == valid) is success
    assert seen == ["reply_revision"]
    detail = nodes["DIALOG_FLOW"]["detail"]
    preview = dialogue_engine.preview("nuan", personas.get("nuan")["rhythm"], [msg])["results"][0]
    assert detail["approach"] == preview["approach"] and detail["approach"]["kind"] == "weighing"
    rev = nodes["LLM_REPLY"]["detail"]["revision"]
    assert rev["accepted"] is success and rev["tokens"] == 33


def test_recipient_question_is_not_a_followup_to_user():
    msg = "帮我写条发给前台的消息，问能否寄存行李。"
    _, d, _, ctx = plan(msg)
    assert d["card"]["recipient_draft"] and not d["kb"] and not d["allow_question"]
    assert "收件人" in ctx
    line = "您好，请问能否寄存行李？"
    assert not llm_reply._policy_violation(line, d)
    assert not llm_reply._policy_violation("你好，请问你们能寄存行李吗？", d)
    assert not plan("我昨天写了条消息，帮我分析哪里不合适。")[1].get("recipient_draft")
    for followup in ("你觉得这样行吗？", "请问您需要我修改吗？"):
        assert llm_reply._policy_violation(line + followup, d) == "question_not_allowed"
    assert llm_reply._policy_violation(line, {"allow_question":False}) == "question_not_allowed"
    hist = [{"role":"user","content":"我周一出门。"}, {"role":"assistant","content":"周一下午？"}]
    assert llm_reply._draft_history(hist, d, msg) == hist[:1]
    assert llm_reply._draft_history(hist, d, "就按你写的改一下。") == hist
    assert llm_reply._needs_revision("您好，周一下午能寄存行李吗？", d, hist, msg)
    assert not llm_reply._needs_revision(line, d, hist, msg)


def test_direct_feasibility_is_not_permission_to_advise():
    _, d, _, ctx = plan("之前没练过。你觉得我现在还来得及吗？", act="listen")
    assert d["card"]["feasibility"] and not d["allow_advice"] and "可行性" in ctx
    assert not plan("同学问我『你觉得我现在还来得及吗？』。")[1]["card"].get("feasibility")


def test_update_ownership_and_contrast():
    for pid in response_focus.comparison_roles():
        _, d, _, _ = plan("我记岔了，是下个月。", pid=pid)
        assert d["card"]["approach"]["kind"] == "self_correction"
        _, d, _, _ = plan("我也觉得可能要改，可是他们一句话都没解释。", pid=pid, act="listen")
        assert d["card"]["approach"]["kind"] == "partial_agreement"
        _, d, _, _ = plan("同事说『我也觉得可能要改，可是他们没解释』。", pid=pid, act="listen")
        assert (d["card"].get("approach") or {}).get("kind") != "partial_agreement"


@pytest.mark.parametrize("stream", [False, True])
def test_fresh_recipient_draft_keeps_only_user_evidence(client, monkeypatch, stream):
    h = account(client, 860 + int(stream))
    sid = session(client, h)
    update = "我记岔了，不是周二，是周四。"
    request = "帮我写条发给场馆的消息，问能不能寄存行李。"
    invented = "您好，请问周四下午可以寄存行李吗？"
    fixed = "您好，请问周四可以寄存行李吗？"
    seen = []

    def scripted(messages):
        if messages[-1]["content"] == request:
            seen.extend(messages)
            return invented
        return "周四下午去也许方便。"

    async def chat(messages, *, scene, **kwargs):
        if scene == "reply_revision":
            assert invented not in str(messages)
            return fixed, {"total_tokens": 15}
        return (scripted(messages), {}) if scene == "reply" else (None, {})

    async def chunks(messages, **kwargs):
        reply = scripted(messages)
        yield {"type": "delta", "text": reply}
        yield {"type": "done", "content": reply, "usage": {}}

    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", chat)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", chunks)
    send(client, h, sid, update)
    result = send(client, h, sid, request, stream)
    assert [m["content"] for m in seen if m["role"] == "user"] == [update, request]
    assert all(m["role"] != "assistant" for m in seen)
    assert result["reply"]["content"] == fixed
    nodes = trace(client, h, result)
    assert nodes["DIALOG_FLOW"]["detail"]["recipient_draft"]
    assert nodes["LLM_REPLY"]["detail"]["revision"]["accepted"]
