"""Check the relationship adapter at the point where the chat uses it."""
from app import personas
from app.services import dialogue_engine, relationship, llm_reply
from test_dialogue_engine_v3 import account, send, session


def replay(*lines):
    return dialogue_engine.preview("nuan", personas.get("nuan")["rhythm"], lines)["results"]


def test_explicit_distance_overrides_trust_until_revoked():
    turns = replay("我信任你。", "请保持一点距离。", "不用那么客气。",
                   "她说，不用保持距离了。", "我还是想聊聊工作。", "不用保持距离了。")
    assert [r["stage"] for r in turns] == ["trust"] + ["user_distance"] * 4 + ["trust"]
    assert turns[-1]["stage_reason"] == "distance_revoked"
    assert llm_reply._policy_violation("宝贝，今天辛苦了。", {"card": {"stage": "user_distance"}}) == "distance"


def test_relationship_is_not_inferred_from_time_or_quotes():
    turns = replay("第一天打卡", "我最近很孤单", "我买了一个月会员",
                   "她说她信任你", "他跟我说：“我信任你”", "假如我信任你，会怎样？")
    assert all(t["stage"] == "first_meeting" for t in turns)
    assert replay("可以像朋友一样聊。")[0]["stage"] == "familiar"
    turns = replay("我信任你", "请保持距离", "我收回之前信任你的话", "不用保持距离了")
    assert turns[-1]["stage"] == "first_meeting"
    assert relationship.transition({"stage": [], "distance": "reserved"}, {"source": []})["distance"] == "reserved"


def test_committed_relationship_is_session_local(client):
    h = account(client, 41)
    sid = session(client, h, "yui")
    first = send(client, h, sid, "别套近乎，保持一点距离。", True)
    assert first["flow"]["relationship"] == "user_distance"
    assert "分寸" in first["reply"]["content"]
    assert send(client, h, sid, "换个话题吧")["flow"]["relationship"] == "user_distance"
    assert send(client, h, session(client, h, "yui"), "你好")["flow"]["relationship"] == "first_meeting"
    assert send(client, h, sid, "不用保持距离了。")["flow"]["relationship"] == "first_meeting"


def test_local_requests_in_unseen_phrasings():
    turns = replay("我今天答辩通过了！", "帮我把这个消息整理成一句发给老师的话，别问我了。",
                   "我还想再静一会儿。", "我之前拒绝过，现在你可以问我一个问题了。")
    assert turns[0]["behavior"] == "celebrate"
    assert turns[1]["advice"] and not turns[1]["question"] and "正文" in turns[1]["context"]
    assert turns[2]["move"] == "quiet"
    assert turns[3]["question"] and not turns[3]["advice"]
    for text in ("面试没有通过了。", "如果考试通过了呢？", "考试通过了吗？", "面试被驳回了，哈哈，太好了。"):
        assert replay(text)[0]["behavior"] != "celebrate"
