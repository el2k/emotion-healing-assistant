"""Additional cases for issues found by the independent audit."""
import pytest
from test_round7_context import plan


@pytest.mark.parametrize("text", ["我爸认为我该回老家。", "我爸说他同事认为我应该换工作。"])
def test_reports_do_not_call_tools(text):
    _, d, _, _ = plan(text, act="help", intent="求助")
    assert d["behavior"] == "listen" and not d["kb"] and not d["allow_advice"]
    _, d, _, _ = plan(text + "你帮我想想怎么回应。")
    assert d["behavior"] == "help" and d["allow_advice"]


@pytest.mark.parametrize("text", ["我并非想安静，我想聊天。", "我不是想静一静，我想和你说话。",
                                  "朋友想静一静，我陪他坐着。"])
def test_quiet_only_when_requested(text):
    f, d, state, _ = plan(text, act="listen")
    assert not f.silence_requested and d["card"]["move"] != "quiet"
    assert state["advice_preference"] != "declined"
    f, d, _, _ = plan("室友想聊天，我想安静一会儿。")
    assert f.silence_requested and d["card"]["move"] == "quiet"


@pytest.mark.parametrize("text", ["哈哈，又被主管批评了，真是太棒了。", "呵呵，这次合作又泡汤了，真开心。"])
def test_irony_prevents_unwanted_celebration(text):
    _, d, _, _ = plan(text, intent="分享", act="celebrate", emotion="喜悦")
    assert d["behavior"] == "listen"
    _, d, _, _ = plan("银杏叶黄了，真开心。", intent="分享", act="celebrate", emotion="喜悦")
    assert d["behavior"] == "celebrate"


def test_definition_vs_quoted_question():
    f, d, _, _ = plan("物理里的『惯性』是什么意思？", act="listen")
    assert f.communicative_intent.value == "seek_info" and d["reason"] == "definition_request"
    _, d, _, _ = plan("朋友问我『惯性是什么意思？』。", act="listen")
    assert not d["allow_advice"]


def test_user_corrects_assistant():
    _, d, _, _ = plan("你弄错了，集合是在明天。", act="chat")
    assert d["behavior"] == "repair"
    assert "corrected" in d["card"]["fact_limits"]
    assert "self_correction" not in d["card"]["fact_limits"]


@pytest.mark.parametrize("text", ["不用帮我想怎么回复经理。", "就想吐槽，别教我怎么开口。"])
def test_declined_task_includes_embedded_question(text):
    frame, d, state, _ = plan(text, intent="求助", act="help")
    assert d["behavior"] == "listen" and not d["allow_advice"] and not d["kb"]
    assert all(w.polarity == "declined" for w in frame.explicit_wills if w.kind == "advice")
    assert state["advice_preference"] == "declined"
    _, d, _, _ = plan(text + "不过请你帮我写一句请假消息。")
    assert d["behavior"] == "help" and d["allow_advice"]


def test_implied_observer_in_local_setting():
    for prefix, observed in [("昨天在公园门口", True), ("我室友昨天在公园门口", False),
                             ("明天在公园门口", False), ("听说在公园门口", False)]:
        _, d, _, _ = plan(prefix + "看见两个人在演奏。", subject="other")
        assert (d["card"]["delivery"] == "observation") == observed
        assert d["card"]["subject"] == "other"


def test_retraction_with_subject_supplied_later():
    for text, own in [("刚才说错了，应该是周日，我记混了两个日期。", True),
                      ("刚才说错了，她记混了两个日期。", False)]:
        _, d, _, _ = plan(text)
        assert (d["card"]["delivery"] == "self_correction") == own


def test_weighing_across_sentences_and_guarded_fallback():
    from app.services import llm_reply
    base = "我想学滑雪，去看看雪山。"
    _, d, state, _ = plan(base + "就是怕摔伤。", intent="分享", emotion="喜悦")
    assert d["card"]["delivery"] == "weighing"
    for reply in ["先别急着买装备。", "装备可以先租。", "先报个体验班。"]:
        assert llm_reply._policy_violation(reply, d) == "advice_not_allowed"
    from app.services import response_focus
    fallbacks = set()
    for pid in response_focus.comparison_roles():
        fallback = llm_reply._fallback(pid, {"emotion_type": "喜悦"}, [], d)
        assert not llm_reply._policy_violation(fallback, d)
        assert llm_reply._fallback(pid, {}, [fallback], d) != fallback
        fallbacks.add(fallback)
    assert len(fallbacks) == 6
    assert plan(base + "朋友就是怕摔伤。")[1]["card"]["delivery"] != "weighing"
    assert plan("我不太确定自己能不能坚持。", prior=state)[1]["card"]["delivery"] != "task"
    assert plan("你能不能帮我想想办法？", prior=state)[1]["allow_advice"]
