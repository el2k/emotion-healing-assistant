# -*- coding: utf-8 -*-
"""语义理解编排层：本地规则保底 + 现有分析复用 + 受约束模型增强。

调用形态（按优先级）：
1. parse() / understand(existing_analysis=...)：零模型调用。复用现有情绪分析
   结果（含可选 semantic 扩展块），叠加本地确定性规则。推荐生产路径。
2. understand() 且 SEMANTIC_STANDALONE_LLM=true：无现有分析时发起一次受约束
   结构化请求（默认关闭，供离线评测；默认测试不消耗真实额度）。
3. 任何模型路径失败 → 本地规则结果 + 不确定性记录，绝不抛错阻断对话。

安全护栏（合并模型输出时强制执行）：
- 用户字面明确意愿（拒绝建议/追问、安静、纠正、结束、换话题）模型不可翻转；
- 继承自上一轮的 declined 意愿，模型不可重新放开；
- 事实必须逐字来自用户原话（规范化子串校验），否则丢弃并记录不确定性；
- 潜在情绪永远 is_speculation=True，置信度上限 0.9；
- high_risk 只增不减；语义层不生成回复、不授权建议/工具/记忆写入。
"""
from __future__ import annotations

import logging
import os
import re

from pydantic import ValidationError

from .. import llm_client
from . import prompts, rules
from .schemas import (
    ACT_TO_INTENT,
    INTENT_TO_ACT,
    CommunicativeIntent,
    ContextRelation,
    Correction,
    DialogueAct,
    Event,
    Fact,
    InferredEmotion,
    Preference,
    RhetoricalFlag,
    SemanticFrame,
    Subject,
    SubjectKind,
    SurfaceEmotion,
    Uncertainty,
)
from ...emotion.lexicon import EMOTION_TYPES

logger = logging.getLogger(__name__)

_WS_RE = re.compile(r"\s+")


def _standalone_enabled() -> bool:
    return os.getenv("SEMANTIC_STANDALONE_LLM", "false").strip().lower() in (
        "1", "true", "yes", "on")


def _norm(text: str) -> str:
    return _WS_RE.sub("", text or "")


def _enum(value, enum_cls, default):
    try:
        return enum_cls(value)
    except (ValueError, TypeError):
        return default


def _locked_wills(frame: SemanticFrame) -> set[str]:
    """本地已确定的意愿类别：模型不得翻转。"""
    locked = {w.kind for w in frame.explicit_wills}
    if frame.silence_requested:
        locked |= {"silence", "advice", "question"}
    # 继承的 declined 同样上锁：重新放开必须由用户本轮字面表达（会形成本地事件）
    if frame.advice_preference == Preference.DECLINED:
        locked.add("advice")
    if frame.question_preference == Preference.DECLINED:
        locked.add("question")
    return locked


def _intent_locked(frame: SemanticFrame) -> bool:
    """字面强信号意图（纠正/结束/换话题/安静/明确拒绝或请求）模型不可翻转。"""
    return bool(frame.explicit_wills or frame.correction or frame.silence_requested
                or frame.communicative_intent in (
                    CommunicativeIntent.END_CHAT, CommunicativeIntent.CORRECTION,
                    CommunicativeIntent.SWITCH_TOPIC, CommunicativeIntent.QUIET_COMPANY,
                    CommunicativeIntent.REFUSE))


# ---------------------------------------------------------------- 本地 + 复用


def parse(text: str, history: list[dict] | None = None,
          previous_state: dict | None = None,
          existing_analysis: dict | None = None) -> SemanticFrame:
    """不调用任何模型的解析接口（同步、离线可用）。

    existing_analysis：现有情绪分析合并结果（emotion.analyzer.analyze 的返回），
    可含 "semantic" 扩展块（见 prompts.ANALYSIS_EXTENSION_PROMPT）。
    """
    local = rules.analyze_local(text, history, previous_state)
    reason = local.pop("_intent_reason", "")
    local.pop("_rule_emotion", None)
    analysis = existing_analysis if isinstance(existing_analysis, dict) else {}

    # 表层情绪：优先采信现有分析（规则+LLM 已交叉校验），修辞遮蔽标记保留
    emotion_type = analysis.get("emotion_type")
    if isinstance(emotion_type, str) and emotion_type in EMOTION_TYPES:
        local["surface_emotion"]["type"] = emotion_type
        score = analysis.get("score")
        if isinstance(score, (int, float)) and not isinstance(score, bool):
            local["surface_emotion"]["intensity"] = max(0.0, min(1.0, float(score)))
    if local["rhetorical_flags"] and any(
            f in local["rhetorical_flags"] for f in ("sarcasm", "forced_positive")):
        local["surface_emotion"]["masked"] = True

    # 危机信号：只增不减（现有分析 + 本地词表，单一来源 HIGH_RISK_WORDS）
    risks = list(local.get("high_risk") or [])
    for item in analysis.get("high_risk") or []:
        if isinstance(item, str) and item and item not in risks:
            risks.append(item)
    local["high_risk"] = risks

    # 现有 dialogue_act 是有界信号：只在本地意图为兜底时补充，
    # 且 help 不得在拒绝建议状态下放开建议（与 dialog_policy 同口径）。
    act = _enum(analysis.get("dialogue_act"), DialogueAct, DialogueAct.UNKNOWN)
    if reason == "default_listen_low_confidence" and act != DialogueAct.UNKNOWN:
        if act == DialogueAct.HELP:
            if local["advice_preference"] != "declined":
                local["communicative_intent"] = CommunicativeIntent.SEEK_ADVICE.value
        else:
            mapped = ACT_TO_INTENT.get(act)
            if mapped:
                local["communicative_intent"] = mapped.value
        local["uncertainties"].append(
            {"about": "communicative_intent",
             "reason": "意图部分依赖现有分析模型的 dialogue_act 信号"})

    local["dialogue_act"] = INTENT_TO_ACT[
        CommunicativeIntent(local["communicative_intent"])].value
    local["source"] = "merged" if analysis else "rule"

    frame = SemanticFrame(**local)
    semantic = analysis.get("semantic")
    if isinstance(semantic, dict):
        frame = merge_model_payload(frame, semantic, text or "")
    return frame


def from_existing_analysis(text: str, analysis: dict,
                           history: list[dict] | None = None,
                           previous_state: dict | None = None) -> SemanticFrame:
    """复用现有模型分析结果的便捷入口（等价于 parse(existing_analysis=...)）。"""
    return parse(text, history, previous_state, existing_analysis=analysis)


# ---------------------------------------------------------------- 模型合并护栏


def merge_model_payload(frame: SemanticFrame, payload: dict,
                        original_text: str) -> SemanticFrame:
    """把模型 semantic 输出合并进本地帧，逐字段校验 + 安全护栏。

    非法枚举回落本地值；事实必须逐字来自原话；字面意愿不可被模型翻转。
    返回新帧（重新走 Pydantic 校验），不修改入参。
    """
    if not isinstance(payload, dict):
        return frame
    data = frame.model_dump()
    locked = _locked_wills(frame)
    intent_locked = _intent_locked(frame)
    norm_text = _norm(original_text)
    uncertainties = list(data["uncertainties"])

    def note(about: str, reason: str) -> None:
        uncertainties.append({"about": about, "reason": reason})

    # 主体与事件：模型理解力更强，允许覆盖；与本地强证据冲突时记录不确定性
    subject = payload.get("subject")
    if isinstance(subject, dict):
        kind = _enum(subject.get("kind"), SubjectKind, None)
        if kind:
            if (frame.subject.kind not in (SubjectKind.UNKNOWN, SubjectKind.MIXED)
                    and kind != frame.subject.kind):
                note("subject", "模型主体判断与本地规则不一致，已采用模型结果，建议复核")
            data["subject"] = {"kind": kind.value,
                               "label": str(subject.get("label") or "")[:60],
                               "evidence": str(subject.get("evidence") or "")[:120]}
    event = payload.get("event")
    if isinstance(event, dict):
        merged_event = dict(data["event"])
        if isinstance(event.get("summary"), str) and event["summary"].strip():
            merged_event["summary"] = event["summary"].strip()[:200]
        for key in ("actor", "experiencer"):
            if isinstance(event.get(key), str) and event[key].strip():
                merged_event[key] = event[key].strip()[:60]
        for key in ("hypothetical", "negated", "quoted"):
            if isinstance(event.get(key), bool):
                merged_event[key] = event[key]
        data["event"] = merged_event

    # 事实：source 合法 + 逐字子串校验，防模型补写
    facts = list(data["explicit_facts"])
    for item in payload.get("explicit_facts") or []:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        source = item.get("source", "user_statement")
        if not isinstance(text, str) or not text.strip():
            continue
        if source not in ("user_statement", "quoted_user_statement"):
            note("explicit_facts", "模型事实来源非法，已丢弃")
            continue
        if _norm(text) not in norm_text:
            note("explicit_facts", "模型事实未通过原文逐字校验，已丢弃")
            continue
        facts.append({"text": text.strip()[:200],
                      "subject_kind": _enum(item.get("subject_kind"), SubjectKind,
                                            SubjectKind.SELF).value,
                      "source": source,
                      "negated": bool(item.get("negated", False))})
    data["explicit_facts"] = facts

    evaluations = payload.get("subjective_evaluations")
    if isinstance(evaluations, list):
        data["subjective_evaluations"] = [
            str(x)[:200] for x in evaluations if isinstance(x, str) and x.strip()][:5]

    # 潜在情绪：必须带依据；schema 强制 is_speculation=True、置信度≤0.9
    inferred = list(data["inferred_emotions"])
    for item in payload.get("inferred_emotions") or []:
        if not isinstance(item, dict):
            continue
        basis = item.get("basis")
        if not isinstance(basis, str) or not basis.strip():
            note("inferred_emotions", "模型推测缺少依据，已丢弃")
            continue
        try:
            confidence = float(item.get("confidence", 0.5))
        except (TypeError, ValueError):
            confidence = 0.5
        inferred.append({"emotion": str(item.get("emotion") or "中性"),
                         "confidence": max(0.0, min(0.9, confidence)),
                         "basis": basis.strip()[:200], "is_speculation": True})
    data["inferred_emotions"] = inferred

    surface = payload.get("surface_emotion")
    if isinstance(surface, dict) and surface.get("type") in EMOTION_TYPES:
        intensity = surface.get("intensity", data["surface_emotion"]["intensity"])
        try:
            intensity = max(0.0, min(1.0, float(intensity)))
        except (TypeError, ValueError):
            intensity = data["surface_emotion"]["intensity"]
        data["surface_emotion"] = {
            "type": surface["type"], "intensity": intensity,
            "masked": bool(surface.get("masked")) or data["surface_emotion"]["masked"]}

    flags = set(data["rhetorical_flags"])
    for flag in payload.get("rhetorical_flags") or []:
        value = _enum(flag, RhetoricalFlag, None)
        if value:
            flags.add(value.value)
    data["rhetorical_flags"] = sorted(flags)

    # 意图：字面强信号上锁；模型只能在本地不确定时细化
    intent = _enum(payload.get("communicative_intent"), CommunicativeIntent, None)
    if intent and not intent_locked:
        data["communicative_intent"] = intent.value
        data["dialogue_act"] = INTENT_TO_ACT[intent].value
    elif intent and intent_locked and intent != frame.communicative_intent:
        note("communicative_intent", "模型意图与用户字面明确意愿冲突，已保留本地判定")

    # 意愿：上锁类别不可翻转
    for key, lock_key in (("advice_preference", "advice"),
                          ("question_preference", "question")):
        value = _enum(payload.get(key), Preference, None)
        if value and lock_key not in locked:
            data[key] = value.value
        elif value and lock_key in locked and value.value != data[key]:
            note(key, "模型意愿与用户明确表达冲突，已保留本地判定")
    if "silence" not in locked and isinstance(payload.get("silence_requested"), bool):
        data["silence_requested"] = payload["silence_requested"]

    if isinstance(payload.get("topic"), str) and payload["topic"].strip():
        data["topic"] = payload["topic"].strip()[:30]
    if isinstance(payload.get("topic_refused"), bool):
        data["topic_refused"] = payload["topic_refused"]
    relation = _enum(payload.get("context_relation"), ContextRelation, None)
    if relation:
        data["context_relation"] = relation.value
    correction = payload.get("correction")
    if (data["correction"] is None and isinstance(correction, dict)
            and isinstance(correction.get("from"), str)
            and isinstance(correction.get("to"), str)
            and correction["from"].strip() and correction["to"].strip()):
        data["correction"] = {"from_text": correction["from"].strip()[:60],
                              "to_text": correction["to"].strip()[:60]}
    new_info = payload.get("new_information")
    if isinstance(new_info, list):
        merged_info = list(data["new_information"])
        for item in new_info:
            if isinstance(item, str) and item.strip() and item.strip() not in merged_info:
                merged_info.append(item.strip()[:200])
        data["new_information"] = merged_info[:5]
    if isinstance(payload.get("focus_shift"), bool):
        data["focus_shift"] = data["focus_shift"] or payload["focus_shift"]

    for item in payload.get("uncertainties") or []:
        if (isinstance(item, dict) and isinstance(item.get("about"), str)
                and isinstance(item.get("reason"), str)
                and item["about"].strip() and item["reason"].strip()):
            uncertainties.append({"about": item["about"].strip()[:60],
                                  "reason": item["reason"].strip()[:200]})
    data["uncertainties"] = uncertainties

    try:
        confidence = float(payload.get("confidence", data["confidence"]))
    except (TypeError, ValueError):
        confidence = data["confidence"]
    data["confidence"] = max(0.1, min(0.95, confidence))

    # 危机信号只增不减
    risks = list(data["high_risk"])
    for item in payload.get("high_risk") or []:
        if isinstance(item, str) and item and item not in risks:
            risks.append(item)
    data["high_risk"] = risks

    try:
        return SemanticFrame(**data)
    except ValidationError:
        logger.warning("semantic payload 合并后校验失败，保留本地帧")
        return frame


# ---------------------------------------------------------------- 统一入口


async def understand(text: str, history: list[dict] | None = None,
                     previous_state: dict | None = None,
                     existing_analysis: dict | None = None,
                     model: str | None = None) -> SemanticFrame:
    """统一语义理解接口。

    - existing_analysis 提供时：零额外模型调用（推荐生产路径）。
    - 未提供且 SEMANTIC_STANDALONE_LLM=true 且 LLM 已配置：一次受约束请求。
    - 其余情况：纯本地规则。任何失败都降级为本地结果并记录不确定性。
    """
    frame = parse(text, history, previous_state, existing_analysis)
    if existing_analysis is not None:
        return frame
    if not _standalone_enabled() or not llm_client.configured():
        return frame
    try:
        messages = prompts.build_standalone_messages(text, history, previous_state)
        content, usage = await llm_client.chat(messages, scene="semantic",
                                               model=model, temperature=0.1)
        payload = prompts.parse_json(content)
        if payload is None:
            raise ValueError("语义分析返回无法解析")
        semantic = payload.get("semantic")
        semantic = semantic if isinstance(semantic, dict) else payload
        frame = merge_model_payload(frame, semantic, text or "")
        frame.source = "llm"
        frame.model = model or llm_client.settings.LLM_MODEL
        frame.usage = usage or {}
    except Exception as exc:  # noqa: BLE001 语义层失败绝不阻断对话
        logger.warning("独立语义分析失败，降级本地规则：%s", exc)
        frame.uncertainties.append(Uncertainty(
            about="source", reason="模型语义分析不可用，已用本地规则降级"))
        frame = SemanticFrame(**frame.model_dump())
    return frame