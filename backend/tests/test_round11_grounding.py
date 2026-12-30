"""Synthetic generation tests. No model quota or archived inputs required."""
import pytest

from app.config import settings
from app.services import llm_reply, reply_grounding as grounding, response_focus
from test_dialogue_engine_v3 import account, send, session
from test_role_trace import trace
from test_round7_context import plan


@pytest.mark.parametrize("message, draft, conflict", [
    ("帮我写一句发给前台，周日取三份材料。", "您好，星期天取三份材料。", False),
    ("帮我写一句发给前台，周日取三份材料。", "您好，周二取三份材料。", True),
    ("帮我写一句发给前台，周一送周二取。", "您好，星期一送星期二取。", False),
    ("帮我写一句发给前台，取三份材料。", "您好，周五取三份材料。", True),
    ("帮我写一句发给前台，取三份材料。", "您好，周四取三份材料。", False),
])
def test_corrected_weekday_uses_user_history_only(message, draft, conflict):
    hist = [{"role":"user","content":"记错了，不是周五，是周四。"},
            {"role":"assistant","content":"周五拿吧。"}]
    _, d, _, _ = plan(message, history=hist, act="help", intent="求助")
    assert d["card"]["recipient_draft"]
    assert bool(llm_reply._needs_revision(draft, d, hist, message)) == conflict


def test_bare_logistics_question_needs_permission_and_cannot_append_a_followup():
    for msg, allowed in [("帮我写一条发给店家的消息，问周末营业吗。", True),
                         ("帮我写一条发给店家的消息，不用问周末营业吗。", False),
                         ("帮我写一条发给店家的消息，感谢昨天的服务。", False)]:
        _, d, _, _ = plan(msg, act="help", intent="求助")
        assert not d["allow_question"]
        assert bool(llm_reply._policy_violation("周末营业吗？", d)) != allowed
        for reply in ("周末营业吗？几点方便？","周末营业吗？你还要改吗？","这句话是否合适？"):
            assert llm_reply._policy_violation(reply, d) == "question_not_allowed"


@pytest.mark.parametrize("message,reply,reason", [
    ("我换了个座位。", "你肯定很紧张。", grounding.MIND),
    ("我换了个座位，我很紧张。", "你肯定很紧张。", ""),
    ("我一点也不紧张。", "你其实很紧张。", grounding.MIND),
    ("同桌说，我很紧张。", "你一定很紧张。", grounding.MIND),
    ("她说『我很紧张』。", "你一定很紧张。", grounding.MIND),
    ("我很开心不起来。", "你一定很开心。", grounding.MIND),
    ("我又核对了一次。", "你真是个细心的人。", grounding.TRAIT),
    ("我是个很细心的人。", "你真是个细心的人。", ""),
    ("我选好了。", "说明你其实心里早有数。", grounding.MIND),
    ("我心里早有数。", "说明你其实心里早有数。", ""),
    ("我选好了。", "这不代表你一定很开心。", ""),
    ("我选好了。", "你其实很紧张吗？", ""),
    ("我选好了。", "我听着也有点紧张。", ""),
    ("我选好了。", "她说『你肯定很开心』。", ""),
])
def test_personal_claims_are_not_general_sentiment_checks(message, reply, reason):
    assert grounding.check(reply, message) == reason


def test_guard_does_not_change_role_plans_or_use_assistant_guesses(monkeypatch):
    msg = "散步的时候我突然想起那年放的风筝。"
    hist = [{"role":"assistant", "content":"你其实很后悔。"}]
    monkeypatch.setattr(settings, "ROLE_FOCUS_ALL_ENABLED", False)
    for pid in (*response_focus.comparison_roles(), "anime"):
        monkeypatch.setattr(settings, "REPLY_GROUNDING_ENABLED", False)
        _, a, old, before = plan(msg, pid=pid, history=hist)
        assert not llm_reply._needs_revision("你其实很后悔。", a, hist, msg)
        monkeypatch.setattr(settings, "REPLY_GROUNDING_ENABLED", True)
        _, b, new, after = plan(msg, pid=pid, history=hist)
        assert (a, old, before) == (b, new, after)
        reason = llm_reply._needs_revision("你其实很后悔。", b, hist, msg)
        assert reason == ("" if pid == "anime" else grounding.MIND)


@pytest.mark.parametrize("msg", ["请让我安静一会儿。", "帮我写一句发给班长，问问何时开会。",
                                 "你觉得还来得及吗？", "我说错了，活动是周四。"])
def test_priority_routes_keep_existing_checks(monkeypatch, msg):
    monkeypatch.setattr(settings, "REPLY_GROUNDING_ENABLED", True)
    _, d, _, _ = plan(msg)
    assert llm_reply._needs_revision("你一定很紧张。", d, [], msg) not in grounding.REASONS


def test_standalone_request_for_quiet_is_not_a_report_or_negation():
    for text in ("请让我安静一会儿。", "让我一个人静一静吧。"):
        frame, d, _, _ = plan(text)
        assert frame.silence_requested and d["card"]["move"] == "quiet"
        assert not d["allow_question"] and not d["allow_advice"]
    for text in ("老师让我安静一会儿。", "别让我安静一会儿。", "她说『请让我安静一会儿』。"):
        assert not plan(text)[0].silence_requested


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("success", [False, True])
def test_only_one_attempt_and_never_expose_invalid_draft(client, monkeypatch, stream, success):
    monkeypatch.setattr(settings, "REPLY_GROUNDING_ENABLED", True)
    h = account(client, 911 + int(stream) + 2*int(success))
    msg = "散步的时候我突然想起那年放的风筝。"
    invalid = "你一定很后悔。"
    valid = "走着走着，那只风筝又浮现在眼前了。"
    calls = []

    async def chat(messages, *, scene, **kwargs):
        if scene == "reply_revision":
            calls.append(scene)
            assert invalid not in str(messages)
            assert messages[-2]["content"] == grounding.MIND
            return (valid if success else invalid), {"total_tokens": 8}
        return (invalid, {}) if scene == "reply" else (None, {})

    async def chunks(messages, **kwargs):
        yield {"type":"delta", "text":invalid}
        yield {"type":"done", "content":invalid, "usage":{}}

    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", chat)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", chunks)
    result = send(client, h, session(client, h), msg, stream)
    assert calls == ["reply_revision"] and invalid not in str(result)
    assert (result["reply"]["content"] == valid) is success
    revision = trace(client, h, result)["LLM_REPLY"]["detail"]["revision"]
    assert revision["grounding"] == "mental_state" and revision["accepted"] is success
    assert invalid not in str(revision) and msg not in str(revision)
