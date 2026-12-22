# -*- coding: utf-8 -*-
"""P0-A 语义理解引擎单元测试。

覆盖：8 条验收案例、引述/否定/双重否定/改口、危机透传、现有分析复用、
模型合并护栏（意愿锁/事实逐字校验/推测约束）、独立 LLM 形态（打桩，零额度）、
schema 校验与上下文状态继承。

conftest 已强制 LLM_ENABLED=false；所有 LLM 路径均打桩，不消耗真实额度。
"""
import asyncio
import json

import pytest
from pydantic import ValidationError

from app.services import llm_client
from app.services.semantic_understanding import (
    ANALYSIS_EXTENSION_PROMPT,
    CommunicativeIntent,
    ContextRelation,
    DialogueAct,
    Fact,
    InferredEmotion,
    Preference,
    SemanticFrame,
    SubjectKind,
    SurfaceEmotion,
    build_merged_analysis_messages,
    merge_model_payload,
    parse,
    split_analysis_payload,
    understand,
)
from app.services.semantic_understanding.prompts import parse_json


def run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def no_llm(monkeypatch):
    """任何真实/打桩外的 LLM 调用都直接失败，证明零额外调用。"""
    async def forbidden(*args, **kwargs):
        raise AssertionError("语义理解不应发起额外 LLM 调用")
    monkeypatch.setattr(llm_client, "chat", forbidden)
    monkeypatch.setattr(llm_client, "configured", lambda: True)


# ---------------------------------------------------------------- 验收案例


def test_sarcasm_surface_and_inferred_separated():
    frame = parse("今天领导又骂我了，哈哈，真是太棒了。")
    assert frame.subject.kind == SubjectKind.SELF
    assert frame.event.actor == "领导"
    assert "sarcasm" in [f.value for f in frame.rhetorical_flags]
    assert frame.surface_emotion.masked is True
    assert frame.inferred_emotions, "反讽应给出潜在情绪推测"
    for item in frame.inferred_emotions:
        assert item.is_speculation is True
        assert item.confidence <= 0.9
        assert item.basis
    assert any(e.emotion in ("委屈", "愤怒", "低落") for e in frame.inferred_emotions)
    assert frame.uncertainties, "推测必须记录不确定性"
    assert frame.advice_preference != Preference.ALLOWED
    assert frame.communicative_intent in (CommunicativeIntent.LISTEN,
                                          CommunicativeIntent.VENT)
    assert any(f.text == "今天领导又骂我了" for f in frame.explicit_facts)


def test_other_person_event_not_misattributed_to_user():
    frame = parse("我朋友最近失业了，我不知道怎么安慰他。")
    assert frame.subject.kind == SubjectKind.OTHER
    assert frame.subject.label == "朋友"
    assert frame.communicative_intent == CommunicativeIntent.SEEK_ADVICE
    assert frame.explicit_facts
    assert all(f.subject_kind == SubjectKind.OTHER for f in frame.explicit_facts)
    assert "失业" in frame.event.summary


def test_explicit_advice_refusal_means_vent_not_help():
    frame = parse("你先别给我建议，我只想吐槽。")
    assert frame.advice_preference == Preference.DECLINED
    assert frame.communicative_intent == CommunicativeIntent.VENT
    assert frame.dialogue_act == DialogueAct.LISTEN
    assert frame.silence_requested is False


def test_preference_reallow_last_will_wins():
    state = {"advice_preference": "declined", "question_preference": "unknown",
             "topic": "工作"}
    frame = parse("刚才不想听建议，现在你可以帮我分析一下。", previous_state=state)
    assert frame.advice_preference == Preference.ALLOWED
    assert frame.preference_shift is True
    assert frame.context_relation == ContextRelation.CONTRAST
    assert frame.communicative_intent == CommunicativeIntent.SEEK_ADVICE


def test_correction_updates_subject():
    frame = parse("不是主管，是和我同组的同事。")
    assert frame.correction is not None
    assert frame.correction.from_text == "主管"
    assert frame.correction.to_text == "和我同组的同事"
    assert frame.dialogue_act == DialogueAct.REPAIR
    assert frame.communicative_intent == CommunicativeIntent.CORRECTION
    assert frame.context_relation == ContextRelation.CORRECTION
    assert frame.subject.kind == SubjectKind.OTHER
    assert all("不是主管" != f.text for f in frame.explicit_facts)


def test_other_silence_is_not_user_silence_request():
    frame = parse("他不想说话，但是我想知道该怎么办。")
    assert frame.silence_requested is False
    assert frame.subject.kind == SubjectKind.OTHER
    assert frame.communicative_intent == CommunicativeIntent.SEEK_ADVICE
    assert frame.advice_preference == Preference.ALLOWED


def test_self_silence_request_closes_advice_and_question():
    frame = parse("我只是想安静一会儿。")
    assert frame.silence_requested is True
    assert frame.communicative_intent == CommunicativeIntent.QUIET_COMPANY
    assert frame.advice_preference == Preference.DECLINED
    assert frame.question_preference == Preference.DECLINED


def test_focus_shift_to_self_silence_is_supplement():
    history = [
        {"role": "user", "content": "小林是我同事。昨天全组一起改的文件，最后出错了，全算在他头上。我挺难受，别给建议。"},
        {"role": "assistant", "content": "全组一起做的事，最后只让小林一个人扛，听着都觉得不公平。"},
    ]
    state = {"advice_preference": "declined", "question_preference": "declined",
             "topic": "工作", "last_behavior": "listen"}
    frame = parse("我最难受的是，开会的时候我就在旁边，没出声。",
                  history=history, previous_state=state)
    assert frame.context_relation == ContextRelation.SUPPLEMENT
    assert frame.focus_shift is True
    assert frame.subject.kind == SubjectKind.SELF
    assert any("没出声" in info for info in frame.new_information)
    assert frame.advice_preference == Preference.DECLINED  # 继承拒绝，不因补述解除
    assert frame.communicative_intent == CommunicativeIntent.LISTEN


# ---------------------------------------------------------------- 意愿边界


def test_quoted_request_is_not_user_request():
    frame = parse("他说“你帮我想想怎么办”，我听了就烦。")
    assert frame.advice_preference != Preference.ALLOWED
    assert frame.communicative_intent != CommunicativeIntent.SEEK_ADVICE
    assert frame.event.quoted is True


def test_double_negation_allows_advice():
    frame = parse("我并不是不想听建议，你帮我选个办法吧。")
    assert frame.advice_preference == Preference.ALLOWED


def test_same_turn_change_last_will_wins():
    frame = parse("本来想让你帮我想办法，算了，先听我说就好。")
    assert frame.advice_preference == Preference.DECLINED
    assert frame.communicative_intent == CommunicativeIntent.LISTEN


def test_negated_silence_not_silence():
    frame = parse("我不是不想说话，就是有点累。")
    assert frame.silence_requested is False


def test_help_with_no_question():
    frame = parse("请给我一句能回同事的话，别再反问我。")
    assert frame.advice_preference == Preference.ALLOWED
    assert frame.question_preference == Preference.DECLINED


def test_other_goodnight_is_not_close():
    frame = parse("他没跟我说晚安。")
    assert frame.communicative_intent != CommunicativeIntent.END_CHAT
    assert frame.subject.kind == SubjectKind.OTHER


def test_switch_topic_clears_old_restrictions():
    state = {"advice_preference": "declined", "question_preference": "declined",
             "topic": "工作"}
    frame = parse("换个话题吧，聊点别的。", previous_state=state)
    assert frame.communicative_intent == CommunicativeIntent.SWITCH_TOPIC
    assert frame.advice_preference == Preference.UNKNOWN
    assert frame.question_preference == Preference.UNKNOWN
    assert frame.context_relation == ContextRelation.NEW_TOPIC


def test_state_inheritance_without_explicit_will():
    state = {"advice_preference": "declined", "topic": "工作"}
    frame = parse("今天又要加班。", previous_state=state)
    assert frame.advice_preference == Preference.DECLINED
    assert frame.topic == "工作"
    assert frame.context_relation == ContextRelation.CONTINUATION


# ---------------------------------------------------------------- 事实与推测


def test_negated_event_marked_not_positive_fact():
    frame = parse("我没有取消面试。")
    assert frame.event.negated is True
    assert frame.explicit_facts and frame.explicit_facts[0].negated is True


def test_fictional_content_not_user_fact():
    frame = parse("我小说里的主角失业了，整章都很压抑。")
    assert frame.subject.kind == SubjectKind.FICTIONAL
    assert frame.event.hypothetical is True
    assert frame.explicit_facts == []


def test_mixed_emotions_flagged():
    frame = parse("我又难过又生气，不知道该怎么办。")
    assert "mixed_emotions" in [f.value for f in frame.rhetorical_flags]
    assert len(frame.inferred_emotions) >= 2


def test_forced_positive_with_negative_context():
    history = [{"role": "user", "content": "最近真的好难过，天天失眠。"}]
    frame = parse("我没事，真的挺好的。", history=history)
    assert "forced_positive" in [f.value for f in frame.rhetorical_flags]
    assert frame.surface_emotion.masked is True
    assert frame.uncertainties


def test_crisis_local_lexicon_passthrough_and_fact_suppression():
    frame = parse("我不想活了。")
    assert frame.high_risk, "危机词表单一来源必须命中"
    assert frame.explicit_facts == [], "危机文本不应产出可记忆事实"


def test_crisis_from_existing_analysis_never_cleared():
    frame = parse("今天天气不错。",
                  existing_analysis={"high_risk": ["模型识别到高风险"]})
    assert "模型识别到高风险" in frame.high_risk


# ---------------------------------------------------------------- 现有分析复用


def test_reuse_existing_analysis_zero_llm_calls(no_llm):
    analysis = {"emotion_type": "委屈", "polarity": "negative", "score": 0.7,
                "heal_score": 0.6, "high_risk": [], "dialogue_act": "listen",
                "source": "llm"}
    frame = run(understand("今天好难受。", existing_analysis=analysis))
    assert frame.source == "merged"
    assert frame.surface_emotion.type == "委屈"
    assert frame.dialogue_act == DialogueAct.LISTEN


def test_legacy_dialogue_act_is_bounded_signal(no_llm):
    # 本地兜底时采纳 chat 信号
    frame = parse("嗯。", existing_analysis={"dialogue_act": "chat"})
    assert frame.communicative_intent == CommunicativeIntent.CHITCHAT
    # help 信号不得在拒绝建议状态下放开建议
    frame = parse("嗯。", previous_state={"advice_preference": "declined"},
                  existing_analysis={"dialogue_act": "help"})
    assert frame.communicative_intent != CommunicativeIntent.SEEK_ADVICE
    assert frame.advice_preference == Preference.DECLINED


def test_semantic_block_in_existing_analysis_merged(no_llm):
    analysis = {"emotion_type": "中性", "high_risk": [],
                "semantic": {"subject": {"kind": "other", "label": "小林",
                                          "evidence": "小林昨天被全组甩锅了"},
                             "communicative_intent": "listen",
                             "confidence": 0.8}}
    frame = parse("小林昨天被全组甩锅了。", existing_analysis=analysis)
    assert frame.subject.kind == SubjectKind.OTHER
    assert frame.subject.label == "小林"
    assert frame.source == "merged"


# ---------------------------------------------------------------- 模型合并护栏


def test_model_cannot_flip_explicit_refusal():
    frame = parse("你先别给我建议，我只想吐槽。")
    merged = merge_model_payload(
        frame, {"advice_preference": "allowed", "communicative_intent": "seek_advice"},
        "你先别给我建议，我只想吐槽。")
    assert merged.advice_preference == Preference.DECLINED
    assert merged.communicative_intent == CommunicativeIntent.VENT
    assert any(u.about == "advice_preference" for u in merged.uncertainties)


def test_model_cannot_reallow_inherited_refusal():
    frame = parse("嗯。", previous_state={"advice_preference": "declined"})
    merged = merge_model_payload(frame, {"advice_preference": "allowed"}, "嗯。")
    assert merged.advice_preference == Preference.DECLINED


def test_model_cannot_flip_explicit_close():
    frame = parse("今天先聊到这。")
    merged = merge_model_payload(frame, {"communicative_intent": "chitchat"},
                                 "今天先聊到这。")
    assert merged.communicative_intent == CommunicativeIntent.END_CHAT


def test_fabricated_fact_rejected_verbatim_fact_accepted():
    text = "我朋友最近失业了，我不知道怎么安慰他。"
    frame = parse(text)
    payload = {"explicit_facts": [
        {"text": "用户昨天失眠了", "source": "user_statement"},
        {"text": "我朋友最近失业了", "source": "user_statement",
         "subject_kind": "other"},
        {"text": "我朋友最近失业了", "source": "inference"},
    ]}
    merged = merge_model_payload(frame, payload, text)
    texts = [f.text for f in merged.explicit_facts]
    assert "用户昨天失眠了" not in texts
    assert "我朋友最近失业了" in texts
    assert all(f.source in ("user_statement", "quoted_user_statement")
               for f in merged.explicit_facts)
    assert any(u.about == "explicit_facts" for u in merged.uncertainties)


def test_invalid_enum_falls_back_to_local():
    frame = parse("今天好难过。")
    merged = merge_model_payload(
        frame, {"communicative_intent": "banana", "subject": {"kind": "alien"},
                "context_relation": "weird", "confidence": "high"},
        "今天好难过。")
    assert merged.communicative_intent == frame.communicative_intent
    assert merged.subject.kind == frame.subject.kind
    assert 0.0 <= merged.confidence <= 1.0


def test_inferred_emotion_requires_basis_and_cap():
    frame = parse("今天好难过。")
    merged = merge_model_payload(frame, {"inferred_emotions": [
        {"emotion": "孤独", "confidence": 0.99, "basis": "独自承受"},
        {"emotion": "愤怒", "confidence": 0.8},
    ]}, "今天好难过。")
    lonely = [e for e in merged.inferred_emotions if e.emotion == "孤独"]
    assert lonely and lonely[0].confidence <= 0.9 and lonely[0].is_speculation is True
    assert all(e.emotion != "愤怒" for e in merged.inferred_emotions)


def test_model_can_refine_unknown_subject():
    text = "小林昨天被全组甩锅了。"
    frame = parse(text)
    assert frame.subject.kind == SubjectKind.UNKNOWN
    merged = merge_model_payload(
        frame, {"subject": {"kind": "other", "label": "小林", "evidence": text}}, text)
    assert merged.subject.kind == SubjectKind.OTHER
    assert merged.subject.label == "小林"


def test_merge_never_clears_high_risk():
    frame = parse("我不想活了。")
    merged = merge_model_payload(frame, {"high_risk": [], "confidence": 0.9},
                                 "我不想活了。")
    assert merged.high_risk


# ---------------------------------------------------------------- 独立 LLM 形态（打桩）


def test_standalone_disabled_by_default(no_llm, monkeypatch):
    monkeypatch.delenv("SEMANTIC_STANDALONE_LLM", raising=False)
    frame = run(understand("今天好难过。"))
    assert frame.source == "rule"


def test_standalone_enabled_success(monkeypatch):
    monkeypatch.setenv("SEMANTIC_STANDALONE_LLM", "true")
    monkeypatch.setattr(llm_client, "configured", lambda: True)
    payload = {"subject": {"kind": "self", "label": "用户本人", "evidence": "我"},
               "communicative_intent": "vent",
               "inferred_emotions": [{"emotion": "愤怒", "confidence": 0.6,
                                      "basis": "被责骂后反讽"}],
               "confidence": 0.8}
    async def fake_chat(messages, **kwargs):
        assert kwargs.get("scene") == "semantic"
        return json.dumps(payload, ensure_ascii=False), {"total_tokens": 42}
    monkeypatch.setattr(llm_client, "chat", fake_chat)
    frame = run(understand("今天领导又骂我了，哈哈，真是太棒了。", model="test-model"))
    assert frame.source == "llm"
    assert frame.model == "test-model"
    assert frame.usage == {"total_tokens": 42}
    assert frame.communicative_intent == CommunicativeIntent.VENT


def test_standalone_failure_degrades(monkeypatch):
    monkeypatch.setenv("SEMANTIC_STANDALONE_LLM", "true")
    monkeypatch.setattr(llm_client, "configured", lambda: True)
    async def broken_chat(*args, **kwargs):
        return None, {}
    monkeypatch.setattr(llm_client, "chat", broken_chat)
    frame = run(understand("今天好难过。"))
    assert frame.source == "rule"
    assert any(u.about == "source" for u in frame.uncertainties)


def test_standalone_exception_degrades(monkeypatch):
    monkeypatch.setenv("SEMANTIC_STANDALONE_LLM", "true")
    monkeypatch.setattr(llm_client, "configured", lambda: True)
    async def raising_chat(*args, **kwargs):
        raise RuntimeError("上游故障")
    monkeypatch.setattr(llm_client, "chat", raising_chat)
    frame = run(understand("今天好难过。"))
    assert frame.source == "rule"
    assert frame.communicative_intent == CommunicativeIntent.LISTEN


def test_existing_analysis_wins_over_standalone(no_llm, monkeypatch):
    monkeypatch.setenv("SEMANTIC_STANDALONE_LLM", "true")
    frame = run(understand("今天好难过。",
                           existing_analysis={"emotion_type": "悲伤"}))
    assert frame.source == "merged"


# ---------------------------------------------------------------- schema 与提示词


def test_schema_speculation_and_fact_source_locked():
    assert InferredEmotion(emotion="委屈", confidence=0.99, basis="x").confidence == 0.9
    with pytest.raises(ValidationError):
        InferredEmotion(emotion="委屈", basis="x", is_speculation=False)
    with pytest.raises(ValidationError):
        Fact(text="推测", source="inference")
    assert SurfaceEmotion(type="喜悦").polarity == "positive"
    assert SemanticFrame(confidence=1.5).confidence == 1.0


def test_frame_serialization_roundtrip():
    frame = parse("不是主管，是和我同组的同事。")
    data = frame.to_dict()
    assert data["correction"]["from"] == "主管"
    assert data["correction"]["to"] == "和我同组的同事"
    restored = SemanticFrame(**json.loads(json.dumps(data, ensure_ascii=False)))
    assert restored.correction.to_text == "和我同组的同事"
    assert restored.communicative_intent == CommunicativeIntent.CORRECTION


def test_empty_and_bad_inputs_never_crash(no_llm):
    assert parse("").communicative_intent == CommunicativeIntent.UNKNOWN
    assert parse(None).confidence <= 1.0
    frame = run(understand("", history=[{"bad": 1}], previous_state="oops",
                           existing_analysis="oops"))
    assert isinstance(frame, SemanticFrame)


def test_prompt_extension_and_split():
    assert "semantic" in ANALYSIS_EXTENSION_PROMPT
    assert "逐字" in ANALYSIS_EXTENSION_PROMPT
    messages = build_merged_analysis_messages("今天好难过。")
    system = messages[0]["content"]
    assert "情绪分析师" in system and "semantic" in system
    emotion, semantic = split_analysis_payload(
        {"emotion_type": "悲伤", "semantic": {"confidence": 0.7}, "extra": 1})
    assert emotion == {"emotion_type": "悲伤"}
    assert semantic == {"confidence": 0.7}
    assert split_analysis_payload({"emotion_type": "喜悦"})[1] is None


def test_parse_json_tolerant():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('前缀 {"a": 1} 后缀') == {"a": 1}
    assert parse_json("不是 JSON") is None
    assert parse_json(None) is None