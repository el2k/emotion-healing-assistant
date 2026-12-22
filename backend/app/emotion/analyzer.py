# -*- coding: utf-8 -*-
"""情绪分析组合器：本地规则必跑（保证离线可用与危机底线），LLM 可选增强。

双引擎交叉校验原则：
- 危机（high_risk）：规则与 LLM 任一命中即视为命中（宁可误报不可漏报）；
- 情绪类别：LLM 给出的类别必须合法，非法或缺失回落规则结果；
- 极性：始终由最终类别推导，保证类别与极性自洽（LLM 单独给的极性不采信）；
- 强度：约束到 [0,1]，LLM 没给就沿用规则打分；命中危机时安抚强度不低于规则值。
"""
from math import isfinite

from . import llm, rule_engine
from .lexicon import EMOTION_TYPES, POLARITY_BY_TYPE


def _clamp(v, default):
    try:
        value = float(v)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(0.0, min(1.0, value)) if not isinstance(v, bool) and isfinite(value) else default


def merge(rule_result: dict, llm_result: dict | None) -> dict:
    """把 LLM 的结构化结果合并到规则结果上（llm_result 为空表示 LLM 不可用，原样返回规则结果）。"""
    if not llm_result:
        return rule_result

    merged = rule_result.copy()

    # 情绪类别：LLM 值必须合法，否则保留规则结果
    emotion_type = llm_result.get("emotion_type")
    if isinstance(emotion_type, str) and emotion_type in EMOTION_TYPES:
        merged["emotion_type"] = emotion_type
    # 极性一律由最终类别推导（规则命中危机时类别固定为低落，已是负向）
    merged["polarity"] = POLARITY_BY_TYPE[merged["emotion_type"]]

    # 强度：LLM 提供了合法数值才采用，否则沿用规则
    if "score" in llm_result:
        merged["score"] = _clamp(llm_result["score"], rule_result["score"])
    if "heal_score" in llm_result:
        merged["heal_score"] = _clamp(llm_result["heal_score"], rule_result["heal_score"])

    # 危机底线：任一引擎命中即命中（规则引擎更保守，永远保留）
    merged["high_risk"] = rule_result["high_risk"] or llm_result.get("high_risk", [])
    if merged["high_risk"]:
        # 规则已判定危机时，LLM 不能把它「降级」成低强度
        merged["heal_score"] = max(merged.get("heal_score", 0.0), rule_result.get("heal_score", 0.0))

    suggestion = llm_result.get("suggestion")
    if isinstance(suggestion, str) and suggestion.strip():
        merged["suggestion"] = suggestion
    merged["source"] = "llm"
    if isinstance(llm_result.get("semantic"), dict):
        merged["semantic"] = llm_result["semantic"]
    act = llm_result.get("dialogue_act")
    if isinstance(act, str) and act in {"listen", "repair", "close", "celebrate", "chat", "help"}:
        merged["dialogue_act"] = act
    # 透传模型与用量信息（chat 服务层记录到 llm_usage_logs）
    merged["llm_model"] = llm_result.get("model", "")
    merged["llm_usage"] = llm_result.get("usage") or {}
    return merged


async def analyze(text: str, use_llm: bool = True,
                  model: str | None = None, rule_result: dict | None = None) -> dict:
    """先跑本地规则，再尝试 LLM 增强（未配置/断路器打开/调用失败则返回规则结果）。

    rule_result：调用方若已经跑过规则引擎（例如链路追踪需要单独记录规则节点），
    直接传入即可，避免同一条消息重复跑两次。
    """
    rule_result = rule_result or rule_engine.analyze(text)

    if not use_llm:
        return rule_result

    llm_result = await llm.analyze(text, model=model)
    return merge(rule_result, llm_result)
