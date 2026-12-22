# -*- coding: utf-8 -*-
"""Codex 2026-12-22 验收：两个 P0 的原始反例回归。"""
import json

import pytest

from app import personas
from app.services import dialog_policy, persona_memory_service
from app.services.llm_reply import _policy_violation


def _token(client, phone):
    response = client.post("/api/auth/register", json={
        "phone": phone, "password": "pass123", "nickname": "P0 验收",
    })
    if response.status_code == 409:
        response = client.post("/api/auth/login", json={"phone": phone, "password": "pass123"})
    return response.json()["token"]


def _session(client, headers, persona_id="yui"):
    response = client.post("/api/chat/sessions", headers=headers,
                           json={"persona_id": persona_id})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _post(client, headers, sid, text):
    response = client.post(f"/api/chat/sessions/{sid}/messages", headers=headers,
                           json={"content": text})
    assert response.status_code == 200, response.text
    return response.json()


def _sse(client, headers, sid, text):
    events = []
    with client.stream("POST", f"/api/chat/sessions/{sid}/messages/stream", headers=headers,
                       json={"content": text}) as response:
        assert response.status_code == 200, response.text
        for line in response.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
                if events[-1]["type"] == "done":
                    break
    meta = next(event for event in events if event["type"] == "meta")
    done = next(event for event in events if event["type"] == "done")
    return meta, done


def _events(client, headers, persona_id="yui"):
    response = client.get(f"/api/chat/persona-events?persona_id={persona_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["items"]


@pytest.mark.parametrize("text", [
    "我朋友明天要去面试，我陪她。",
    "我没有取消面试。",
    "面试要是失败了怎么办？",
    "他说“我明天要参加面试”，不是我自己。",
    "我不是明天要去面试。",
    "如果明天要去面试，我会提前准备。",
])
def test_p0_memory_rejects_other_negated_quoted_and_hypothetical(client, text):
    headers = {"Authorization": f"Bearer {_token(client, '13922000001')}"}
    sid = _session(client, headers)
    _post(client, headers, sid, text)
    assert persona_memory_service._extract_event(text) is None
    assert _events(client, headers) == []


def test_p0_negated_cancellation_does_not_supersede_valid_plan(client):
    headers = {"Authorization": f"Bearer {_token(client, '13922000002')}"}
    sid = _session(client, headers)
    _post(client, headers, sid, "我明天要去面试。")
    _post(client, headers, sid, "我没有取消面试。")
    events = _events(client, headers)
    assert len(events) == 1
    assert events[0]["fact"] == "用户提到即将参加面试"


@pytest.mark.parametrize("channel", ["post", "sse"])
def test_p0_recall_requires_matching_topic(client, channel):
    headers = {"Authorization": f"Bearer {_token(client, '13922000003')}"}
    _post(client, headers, _session(client, headers), "我明天要去面试。")
    sid = _session(client, headers)
    question = "你还记得我家猫叫什么吗？"
    if channel == "post":
        result = _post(client, headers, sid, question)
        reply = result["reply"]["content"]
    else:
        _meta, done = _sse(client, headers, sid, question)
        reply = done["reply"]["content"]
    assert "面试" not in reply
    assert "即将参加面试" not in reply


@pytest.mark.parametrize("text,behavior,allow_advice,allow_question", [
    ("别给我建议。", "listen", False, False),
    ("不用给我建议，我只想静一静。", "listen", False, False),
    ("我不想知道怎么办，我就是难过。", "listen", False, False),
    ("我不想听建议，也别问了。", "listen", False, False),
    ("我不想听建议，你可以听我说完吗", "listen", False, False),
    ("别再问了，帮我写一句道歉的话。", "help", True, False),
    ("他没跟我说晚安，我有点难过。", "listen", False, False),
    ("今天上班被说了，哈哈真倒霉。", "listen", False, False),
    ("我并不是不想听建议，你帮我选个办法吧", "help", True, False),
])
def test_p0_policy_acceptance_counterexamples(text, behavior, allow_advice, allow_question):
    decision, _ = dialog_policy.decide(
        text=text, persona_id="yui", intent="倾诉", risks=[], emotion_type="悲伤",
        trajectory={"level": 1}, previous_state=None, recent_replies=[], image_only=False,
    )
    assert decision["behavior"] == behavior
    assert decision["allow_advice"] is allow_advice
    assert decision["allow_question"] is allow_question


@pytest.mark.parametrize("text,expected", [
    ("你先去喝杯水，再出去走十分钟。", "advice_not_allowed"),
    ("要不你先去散步吧。", "advice_not_allowed"),
    ("告诉我你现在在哪里。", "question_not_allowed"),
])
def test_p0_final_output_guard_blocks_imperatives(text, expected):
    policy = {"allow_advice": False, "allow_question": False}
    assert _policy_violation(text, policy) == expected


@pytest.mark.parametrize("channel", ["post", "sse"])
def test_p0_refusal_applies_to_decision_and_final_text(client, monkeypatch, channel):
    headers = {"Authorization": f"Bearer {_token(client, '13922000004')}"}
    sid = _session(client, headers)

    def choose_worst(lines):
        return next((line for line in lines if "击掌" in line), lines[-1])

    monkeypatch.setattr(personas.random, "choice", choose_worst)
    text = "不用给我建议，我只想静一静。"
    if channel == "post":
        result = _post(client, headers, sid, text)
        flow, reply = result["flow"], result["reply"]["content"]
    else:
        meta, done = _sse(client, headers, sid, text)
        flow, reply = meta["flow"], done["reply"]["content"]
    assert flow["behavior"] == "listen"
    assert flow["allow_advice"] is False and flow["allow_question"] is False
    assert "？" not in reply and "?" not in reply
    assert "击掌" not in reply and "深呼吸" not in reply
    assert "好消息" not in reply


def test_p0_help_template_completes_apology_request(client):
    headers = {"Authorization": f"Bearer {_token(client, '13922000006')}"}
    sid = _session(client, headers)
    result = _post(client, headers, sid, "别再问了，帮我写一句道歉的话。")
    assert result["flow"]["behavior"] == "help"
    assert result["flow"]["allow_question"] is False
    assert "对不起" in result["reply"]["content"]
    assert "？" not in result["reply"]["content"] and "?" not in result["reply"]["content"]


def test_p0_listen_template_does_not_celebrate_frustration(client):
    headers = {"Authorization": f"Bearer {_token(client, '13922000007')}"}
    sid = _session(client, headers)
    result = _post(client, headers, sid, "今天上班被说了，哈哈真倒霉。")
    assert result["flow"]["behavior"] == "listen"
    assert "好消息" not in result["reply"]["content"]
    assert "拍手" not in result["reply"]["content"]


def test_p0_switch_topic_template_addresses_requested_topic(client):
    headers = {"Authorization": f"Bearer {_token(client, '13922000005')}"}
    sid = _session(client, headers)
    result = _post(client, headers, sid, "换个话题，给我讲讲天文。")
    assert result["flow"]["behavior"] == "switch_topic"
    assert "天文" in result["reply"]["content"]
    assert "小猫" not in result["reply"]["content"]
