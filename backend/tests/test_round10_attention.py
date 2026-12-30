"""Round ten. Selection only, never an expansion of the user's permissions."""
import pytest

from app import personas
from app.config import settings
from app.services import dialogue_engine, role_attention, response_focus, llm_reply, turn_plan
from test_round7_context import plan
from test_role_trace import trace
from test_dialogue_engine_v3 import account, send, session


def test_rank_only_cues_available_in_the_current_message(monkeypatch):
    text = "我练了三遍，我最后选了慢的那首，我很开心。"
    for pid, expected in (("nuan", "joy"), ("mama", "effort"), ("sister", "choice")):
        monkeypatch.setattr(settings, "ROLE_ATTENTION_ENABLED", False)
        _, old, old_state, _ = plan(text, pid=pid, act="celebrate", emotion="喜悦")
        monkeypatch.setattr(settings, "ROLE_ATTENTION_ENABLED", True)
        _, d, state, ctx = plan(text, pid=pid, act="celebrate", emotion="喜悦")
        old_focus = old["card"].pop("response_focus")
        focus = d["card"].pop("response_focus")
        assert not old_focus["matched"] and focus["matched"] and focus["cue"] == expected
        assert set(focus["candidates"]) == {"effort", "choice", "joy"}
        assert old == d and old_state == state
        assert ctx.count(focus["focus"]) == 1 and old_focus["focus"] not in ctx
        assert text not in str(focus)


@pytest.mark.parametrize("text", [
    "她改了三遍，挺高兴的。", "我室友改了三遍，挺高兴的。",
    "假如我练了三遍就会呢？", "同学说，我练了三遍。",
    "我没练过，我并不高兴。", "我试了三遍。她很开心。",
    "我练了三遍，朋友很开心。", "我很高兴不起来。",
])
def test_never_borrow_another_persons_joy(text):
    assert not role_attention.choose({"attention":[{"cue":"joy","instruction":"回应喜悦"}]}, text, "good_news")


def test_continuation_and_missing_preference():
    p = response_focus._profiles()["nuan"]
    assert role_attention.choose(p, "我试了三遍，心里很高兴。", "good_news")["cue"] == "joy"
    assert not role_attention.choose({"attention":None}, "我很高兴。", "good_news")
    assert not role_attention.choose(p, "我到站了。很开心。", "good_news")


@pytest.mark.parametrize("text", [
    "老师说，我练了三遍，我很开心。",
    "老师回复道，我想起那天的事了。",
    "我不觉得，我很开心。",
    "我很开心，才怪。",
    "我很开心，只是装的。",
    "我练了三遍，很开心的是她。",
    "我练了三遍，最开心的人是我姐。",
    "我收到一包零食，开心果也有了。",
    "我开心果吃完了。",
    "我开心个鬼啊今天。",
])
def test_ambiguous_or_denied_feeling_preserves_the_original_plan(monkeypatch, text):
    monkeypatch.setattr(settings, "ROLE_ATTENTION_ENABLED", False)
    _, old, old_state, old_ctx = plan(text)
    assert old["card"]["response_focus"]["matched"] is False
    monkeypatch.setattr(settings, "ROLE_ATTENTION_ENABLED", True)
    _, new, state, ctx = plan(text)
    assert (new, state, ctx) == (old, old_state, old_ctx)


def test_subject_switch_only_excludes_misattributed_evidence():
    _, d, _, _ = plan("我练了三遍，很开心的是她。", pid="sister",
                      act="celebrate", emotion="喜悦")
    focus = d["card"]["response_focus"]
    assert focus["cue"] == "effort" and focus["candidates"] == ["effort"]
    for text in ("我练了三遍，挺开心的。", "我很高兴的是她回来了。", "我收到朋友的消息，很开心。"):
        _, d, _, _ = plan(text)
        assert d["card"]["response_focus"]["cue"] == "joy"


@pytest.mark.parametrize("enabled", [False, True])
def test_unquoted_report_cannot_supply_primary_or_alternate_evidence(monkeypatch, enabled):
    monkeypatch.setattr(settings, "ROLE_ATTENTION_ENABLED", enabled)
    text = "老师说，我练了三遍，我很开心。"
    for pid in response_focus.comparison_roles():
        _, d, _, ctx = plan(text, pid=pid)
        focus = d["card"]["response_focus"]
        assert not focus["matched"] and "cue" not in focus
        assert focus["focus"] in ctx and text not in str(focus)
    _, d, _, _ = plan("我练了三遍，我很开心。", pid="mama")
    assert d["card"]["response_focus"]["matched"]
    assert "cue" not in d["card"]["response_focus"]


@pytest.mark.parametrize(("text", "expected"), [
    ("我练了三遍，开心的她在看我。", None),
    ("我收到了回复，挺开心的。", "joy"),
    ("我讲了个鬼故事，我很开心。", "joy"),
    ("老实说，我很开心。", "joy"),
])
def test_check_the_expression_in_context(text, expected):
    _, d, _, _ = plan(text)
    assert d["card"]["response_focus"].get("cue") == expected


@pytest.mark.parametrize("text", [
    "教练说，刚才我很开心。", "我喜欢的不是这种深绿色。",
    "我练了四遍的话就好了。", "我练了三遍的话，很开心。",
])
def test_shared_evidence_checks_in_both_routes(text, monkeypatch):
    for pid in response_focus.comparison_roles():
        for enabled in (False, True):
            monkeypatch.setattr(settings, "ROLE_ATTENTION_ENABLED", enabled)
            _, d, _, _ = plan(text, pid=pid)
            focus = d["card"].get("response_focus") or {}
            assert not focus.get("matched") and not focus.get("cue")


def test_same_memory_different_explicit_priorities():
    text = "我想起以前的杯子，我更喜欢现在这只。"
    for pid, cue in (("nuan", "memory"), ("hinata", "preference"), ("yui", "preference")):
        _, d, _, ctx = plan(text, pid=pid)
        focus = d["card"]["response_focus"]
        assert focus["cue"] == cue
        assert focus["candidates"] == ["memory", "preference"]
        assert ctx.count(focus["focus"]) == 1


@pytest.mark.parametrize("request_text", [
    "帮我写一句发给维修师傅，问问能否刷卡。",
    "替我拟一段转给活动负责人，问还收不收报名。",
    "请你写句话发给图书管理员，问能不能续借。",
])
def test_outgoing_draft_without_message_noun(request_text):
    for pid in response_focus.comparison_roles():
        _, decision, _, ctx = plan(request_text, pid=pid, act="help", intent="求助")
        assert decision["card"].get("recipient_draft") and "收件人" in ctx
        assert not decision["kb"] and not decision["allow_question"]
        outgoing = "你好，我想确认一下能否刷卡？"
        assert not llm_reply._policy_violation(outgoing, decision)
        for extra in ("你觉得合适吗？", "想确认一下这个版本可以吗？", "请问您还需要修改吗？"):
            assert llm_reply._policy_violation(outgoing + extra, decision) == "question_not_allowed"
        assert llm_reply._policy_violation(outgoing, {"allow_question": False}) == "question_not_allowed"


@pytest.mark.parametrize("text", [
    "我昨天写了一句发给同事。", "帮我写一句发给我自己", "帮我写一段发给我看。",
    "帮我分析怎么写一句发给店员。", "帮我写句标语，别发给别人。",
])
def test_recipient_draft_requires_a_real_recipient(text):
    assert not turn_plan.recipient_draft(text)


@pytest.mark.parametrize("stream", [False, True])
def test_outbound_question_without_message_noun_is_delivered(client, monkeypatch, stream):
    h = account(client, 896 + int(stream))
    sid = session(client, h)
    msg = "帮我写一句发给场地方，问问能不能带宠物。"
    reply = "你好，想确认一下能不能带宠物？"
    async def chat(messages, *, scene, **kwargs):
        assert scene != "reply_revision"
        return (reply, {}) if scene == "reply" else (None, {})
    async def chunks(messages, **kwargs):
        yield {"type": "delta", "text": reply}
        yield {"type": "done", "content": reply, "usage": {}}
    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", chat)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", chunks)
    result = send(client, h, sid, msg, stream)
    assert result["reply"]["content"] == reply
    assert trace(client, h, result)["DIALOG_FLOW"]["detail"]["recipient_draft"]


@pytest.mark.parametrize("text", [
    "我没拿到通知，我练了三遍也没用。",
    "我没收到回信。",
    "我没有拿到奖，但我很开心。",
    "我没有成功，后来通过了。",
])
def test_analyzer_celebration_is_not_evidence_of_a_denied_result(monkeypatch, text):
    for pid in response_focus.comparison_roles():
        monkeypatch.setattr(settings, "ROLE_ATTENTION_ENABLED", False)
        _, old, old_state, old_ctx = plan(text, pid=pid, act="celebrate", emotion="喜悦")
        monkeypatch.setattr(settings, "ROLE_ATTENTION_ENABLED", True)
        _, new, state, ctx = plan(text, pid=pid, act="celebrate", emotion="喜悦")
        assert (new, state, ctx) == (old, old_state, old_ctx)
        focus = new["card"]["response_focus"]
        assert focus["scene"] == "结果含否定" and not focus["matched"]
        assert focus["focus"] in ctx and text not in str(focus)
        _, positive, _, _ = plan("我终于拿到了通知。", pid=pid, act="celebrate", emotion="喜悦")
        assert positive["card"]["response_focus"]["scene"] == "明确进展"


@pytest.mark.parametrize("text", [
    "我想安静一会儿。", "我想试唱，又怕跑调。", "帮我写一句回复。",
    "我亲眼看见有人捡到了一串钥匙。", "他问我『我练了三遍，很开心』。",
    "我记岔了，演出在下周。", "请你保持一点距离。"
])
def test_cue_selection_cannot_override_priority(text):
    _, d, _, _ = plan(text)
    assert not (d["card"].get("response_focus") or {}).get("cue")


@pytest.mark.parametrize("stream", [False,True])
def test_trace_matches_preview_without_private_text(client, stream):
    text = "走路的时候我突然想起那天的路灯。"
    h = account(client, 871 + int(stream))
    nodes = trace(client, h, send(client, h, session(client, h), text, stream))
    focus = nodes["DIALOG_FLOW"]["detail"]["response_focus"]
    preview = dialogue_engine.preview("nuan", personas.get("nuan")["rhythm"], [text])
    assert focus == preview["results"][0]["response_focus"]
    assert focus["cue"] == "memory" and "路灯" not in str(focus)
