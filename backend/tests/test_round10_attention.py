"""Round ten. Selection only, never an expansion of the user's permissions."""
import pytest

from app import personas
from app.config import settings
from app.services import dialogue_engine, role_attention, response_focus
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
