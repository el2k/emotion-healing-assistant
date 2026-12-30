"""Delivery decisions under deliberately conflicting analyzer hints."""
import pytest

from app import personas
from app.config import settings
from app.services import dialog_policy, dialogue_engine, llm_reply, role_card, turn_plan, response_focus
from test_dialogue_engine_v3 import account, send, session
from test_role_trace import trace
from test_round7_context import plan


@pytest.mark.parametrize("pid", response_focus.comparison_roles())
def test_observer_can_chat_without_owning_the_event(pid):
    msg = "下班路过码头，看到有人在给船刷蓝漆。"
    frame, d, _, ctx = plan(msg, pid=pid, subject="other")
    card = d["card"]
    assert card["subject"] == frame.subject.kind.value == "other"
    assert card["delivery"] == "observation" and card["response_focus"]["scene"] == "日常分享"
    assert "other" in card["fact_limits"]
    assert not d["allow_advice"] and not d["kb"] and d["allow_question"]
    rendered = turn_plan.render(d, ctx, ["我上次也到过这里。"])
    assert "我上次也到过这里" not in rendered and "不假装去过现场" in rendered
    assert rendered.count("【本轮行为】") == 1
    assert not role_card.select_demo([{"id": "bad"}], card, {}, {})


@pytest.mark.parametrize("msg", [
    "同事下班路过码头，看到一艘蓝色的船。",
    "她说，路过学校时看到有人在踢球。",
    "明天我想去湖边看看，希望能看到海鸥。",
    "我没看到他说的那幅画。",
    "你刚才看见什么了吗？",
    "我同事说『我路过码头，看到有人在给船刷蓝漆。』",
    "假如我在河边看到小鸭子呢？",
])
def test_observation_requires_witness(msg):
    _, d, _, _ = plan(msg, subject="other")
    assert d["card"]["delivery"] != "observation"


@pytest.mark.parametrize("msg", [
    "我想换个城市工作，又怕离家太远。",
    "我想帮她庆祝，又怕她觉得有压力。",
    "我有点心动，又怕用不了几次。",
    "我想买台投影仪。挺心动的，可是又怕占地方。",
    "同事把展台帮我订好了。我想好好谢她，又怕她不自在。",
    "我想送她一盆花，可是又怕添麻烦。",
])
def test_weighing_does_not_infer_advice_permission(msg):
    _, d, state, ctx = plan(msg, intent="求助", act="help", emotion="焦虑")
    assert d["reason"] == d["card"]["delivery"] == "weighing"
    assert not d["allow_advice"] and not d["kb"] and not d["allow_question"]
    assert state["advice_preference"] == "unknown"
    assert "别列利弊" in ctx
    _, next_d, _, _ = plan("现在帮我想想办法。", prior=state, act="listen")
    assert next_d["behavior"] == "help" and next_d["allow_advice"]


@pytest.mark.parametrize("msg", [
    "我想周末爬山，又怕累。你帮我分析一下。",
    "我想周末爬山，又怕累。你觉得该怎么办？",
])
def test_actual_request_has_priority(msg):
    _, d, _, _ = plan(msg, act="listen")
    assert d["card"]["delivery"] == "task" and d["allow_advice"]


@pytest.mark.parametrize("msg", [
    "我想出去工作，家里人又怕太远。",
    "室友说她想学车，又怕考不过。",
    "同事说『我想和她商量，又怕打扰她』。",
    "我想请她来，她又怕太忙。",
    "我想报名了。朋友却怕选不上。",
])
def test_other_persons_reservation_is_not_the_users(msg):
    f, _, _, _ = plan(msg)
    assert not turn_plan.weighing(msg, f)


def test_voice_stays_distinct_without_a_lens_and_opt_out_works(monkeypatch):
    msg = "他下班回家发现门口多了一只纸箱。"
    voices = set()
    for pid in response_focus.comparison_roles():
        _, d, _, ctx = plan(msg, pid=pid)
        a = d["card"]
        assert not a.get("response_focus") and a["delivery"] == "voice"
        assert a["voice"] in ctx
        voices.add(a["voice"])
    assert len(voices) == 6
    monkeypatch.setattr(settings, "ROLE_FOCUS_ALL_ENABLED", False)
    assert "delivery" not in plan(msg, pid="anime")[1]["card"]
    monkeypatch.setattr(settings, "TURN_PLAN_ENABLED", False)
    _, old, _, _ = plan("我想参加，又怕时间冲突。", intent="求助", act="help")
    assert old["behavior"] == "help" and "delivery" not in old["card"]


@pytest.mark.parametrize("msg,mode", [
    ("请保持一点距离。", "restrained"),
    ("我刚才说错了，不是大院，是小区。", "self_correction"),
    ("帮我写一句回老师的话。", "draft"),
    ("我想静一静。", None),
])
def test_task_and_distance_outrank_style(msg, mode):
    _, d, _, _ = plan(msg)
    assert d["card"].get("delivery") == mode
    assert not d["card"].get("voice")


def test_final_question_limit_is_not_undone_by_invitation():
    msg = "你可以问我一个问题。"
    frame = dialogue_engine.interpret(msg, [], {}, {"emotion_type": "平静"})
    recent = ["今天呢？", "然后呢？"]
    decision, state = dialog_policy.decide(
        text=msg, persona_id="nuan", intent="闲聊", risks=[], trajectory={},
        emotion_type="平静", recent_replies=recent, frame=frame)
    assert decision["reason"] == "invited_question" and not decision["allow_question"]
    profile = dialogue_engine.profile("nuan")
    role_card.plan("nuan", msg, {}, decision, state, profile=profile, frame=frame)
    ctx = dialogue_engine.enrich(profile, frame, msg, {}, state, decision, [])
    final = turn_plan.render(decision, ctx, recent)
    assert "提一个简短问题" not in final and "不要提出任何问题" in final


@pytest.mark.parametrize("stream", [False, True])
def test_preview_matches_prompt_and_trace(client, monkeypatch, stream):
    h = account(client, 820 + int(stream))
    msg = "我想去旅行，又怕没有时间。"
    preview = dialogue_engine.preview("nuan", personas.get("nuan")["rhythm"], [msg])["results"][0]
    seen = []

    async def chat(messages, *, scene, **kwargs):
        if scene == "reply":
            seen.extend(messages)
            return "时间紧，这趟旅行就有点悬了。", {}
        return None, {}

    async def chunks(messages, **kwargs):
        seen.extend(messages)
        yield {"type": "done", "content": "时间紧，这趟旅行就有点悬了。", "usage": {}}

    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", chat)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", chunks)
    result = send(client, h, session(client, h), msg, stream)
    nodes = trace(client, h, result)
    detail = nodes["DIALOG_FLOW"]["detail"]
    assert preview["delivery"] == detail["delivery"] == "weighing"
    assert preview["voice"] == detail["voice"]
    assert nodes["ROLE_DEMO"]["output"]["count"] == 0
    assert [m["content"] for m in seen if "【本轮行为】" in m["content"]] == [preview["context"]]
