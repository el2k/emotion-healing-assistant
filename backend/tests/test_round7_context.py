"""Offline regression tests. Simulate the analyzer as well as the preview path."""
import pytest

from app import personas
from app.services import dialog_policy, dialogue_engine, response_focus, role_card
from app.services.semantic_understanding import rules


def plan(message, *, pid="nuan", intent="倾诉", act="chat", history=None,
         prior=None, subject=None, emotion="平静"):
    analysis = {"dialogue_act": act, "emotion_type": emotion}
    if subject:
        analysis["semantic"] = {"subject": {"kind": subject}}
    history, prior = history or [], prior or {}
    frame = dialogue_engine.interpret(message, history, prior, analysis)
    decision, state = dialog_policy.decide(
        text=message, persona_id=pid, intent=intent, risks=[], emotion_type=emotion,
        trajectory={}, previous_state=prior, dialogue_act=act, frame=frame)
    profile = dialogue_engine.profile(pid)
    role_card.plan(pid, message, prior, decision, state, profile=profile, frame=frame,
                   rhythm=personas.get(pid)["rhythm"])
    context = dialogue_engine.enrich(profile, frame, message, prior, state, decision, history)
    return frame, decision, state, context


@pytest.mark.parametrize("text", [
    "我高中同桌小唐正在帮我改讲稿。", "她帮我写了一句开场白。", "朋友在帮我想办法。",
    "室友已经帮我选过一次了。", "昨天老师帮我分析了一遍。",
])
def test_report_is_not_permission(text):
    f, d, s, _ = plan(text, intent="求助", act="help")
    assert f.subject.kind.value == "other"
    assert not f.explicit_wills and f.communicative_intent.value == "listen"
    assert d["behavior"] == "listen" and not d["allow_advice"] and not d["kb"]
    assert s["advice_preference"] == "unknown"


@pytest.mark.parametrize("text", [
    "帮我改一下开头。", "朋友正在帮我改文章，你也帮我写一句收尾。",
    "我同事说你可以帮我改文案。", "请帮我分析一下朋友的处境。",
    "他帮我选过一次，但我还想听建议。", "我朋友的事，你能帮我想想办法吗？",
])
def test_real_request_after_report(text):
    f, d, s, _ = plan(text, intent="倾诉", act="listen")
    assert d["behavior"] == "help" and d["allow_advice"]
    assert f.advice_preference.value == s["advice_preference"] == "allowed"
    assert len(rules.mask_reported_wills(text)) == len(text)


def test_no_reopening_and_last_request_wins():
    _, d, s, _ = plan("同学帮我改作业了，你先别给我建议。", intent="求助", act="help")
    assert not d["allow_advice"] and s["advice_preference"] == "declined"
    _, d, s, _ = plan("同学还帮我改了作文。", prior=s, intent="求助", act="help")
    assert not d["allow_advice"] and s["advice_preference"] == "declined"


@pytest.mark.parametrize("act", ["repair", "listen", "help"])
def test_emphasis_is_not_repair(act):
    f, d, s, ctx = plan("我最怕的不是上台，是忘了第一句。", act=act, intent="求助")
    assert f.focus_shift and f.correction is None
    assert d["behavior"] == "listen" and not d["allow_advice"] and not s["correction"]
    assert "corrected" not in d["card"].get("fact_limits", [])
    assert "转折" in ctx


def test_real_correction_still_wins():
    f, d, s, _ = plan("不是周六，是周日。我最担心的不是迟到，是没赶上车。")
    assert d["behavior"] == "repair" and f.correction
    assert s["correction"] == {"from": "周六", "to": "周日"}
    assert "corrected" in d["card"]["fact_limits"]


def test_chat_personality_without_changing_permissions():
    for subject in ("self", "mixed"):
        cards = []
        for pid in response_focus.comparison_roles():
            _, d, _, ctx = plan("楼下的花店居然摆了个小风车。", pid=pid, subject=subject)
            assert d["behavior"] == "chat" and d["allow_question"] and not d["allow_advice"]
            assert "去过现场" in ctx
            cards.append(d["card"]["response_focus"]["focus"])
        assert len(set(cards)) == 6


@pytest.mark.parametrize("text", [
    "你好", "你平时有什么爱好？", "你还记得上次说过什么吗？", "你可以问我一个问题。",
])
def test_direct_chat_keeps_answer(text):
    _, d, _, _ = plan(text)
    assert not d["card"].get("response_focus")


def test_stated_choice_survives_new_reason():
    history = [{"role": "user", "content": "我是真的不想参加。"}]
    message = "别给我建议。我最担心的不是比赛，是老师会失望。"
    _, d, _, _ = plan(message, act="repair", history=history)
    assert d["behavior"] == "listen" and "choice" in d["card"]["fact_limits"]
    check = response_focus.fact_revision
    bad = "你不是不想参加，只是怕老师失望。"
    assert check(bad, d["card"], message, history)
    assert not check("不想参加，也会担心老师的感受。", d["card"], message, history)
    assert not check(bad, d["card"], message, [dict(history[0], role="assistant")])
    assert not check(bad, d["card"], "我改主意了，还是想参加。", history)
    assert not check(bad, d["card"], "她说「我不想参加」。")
    assert not check(bad, d["card"], "我不是不想参加。")
    assert not check(bad, d["card"], "我不想跳舞。")
    assert check(bad, d["card"], "我决定了，我不想参加。")
    assert not check(bad, d["card"], "如果我不想参加，会怎样？")


def test_omitted_subject_only_in_same_speakers_choice():
    text = "我愿意参加，但不想主持。"
    _, d, _, _ = plan(text)
    assert "choice" in d["card"]["fact_limits"]
    assert response_focus.fact_revision("你不是不想主持，只是紧张。", d["card"], text)
    for msg in ["我想参加，她不想主持。", "我想参加。不想主持。", "如果我想参加，但不想主持呢？",
                "我想参加，「不想主持」是她说的。", "我愿意参加，但不想主持。现在想试试了。"]:
        assert not response_focus._latest_choice(msg, [])


@pytest.mark.parametrize("pid", response_focus.comparison_roles())
def test_user_changes_fact_without_triggering_persona_apology(pid):
    from app.services import llm_reply
    msg = "等一下，我之前记错了，不是周五，是周四。"
    _, decision, _, ctx = plan(msg, pid=pid)
    card = decision["card"]
    assert decision["behavior"] == "repair"
    assert "self_correction" in card["fact_limits"] and not card["bank"]
    assert "不揽错" in ctx
    assert dialogue_engine.profile(pid).cognition.mistake_admission not in ctx
    assert "弄错" not in role_card.direction(card, [])
    assert "我" not in llm_reply._fallback(pid, {}, [], decision, msg)
    for text in ("你理解错了，不是周五，是周四。", "她说「我记错了」，其实是周四。"):
        _, other, _, _ = plan(text, pid=pid)
        assert "self_correction" not in other["card"].get("fact_limits", [])
