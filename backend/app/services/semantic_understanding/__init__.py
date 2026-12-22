# -*- coding: utf-8 -*-
"""对话语义理解引擎（P0-A）。

把用户自然语言转换为结构化 SemanticFrame，供动态行为决策引擎使用。
只负责理解：不生成回复、不授权建议/工具/记忆写入、不降低危机识别优先级。

快速上手::

    from app.services.semantic_understanding import understand, parse

    # 生产推荐：复用现有情绪分析结果，零额外模型调用
    frame = await understand(text, history=history,
                             previous_state=policy_state,
                             existing_analysis=emotion_result)

    # 纯本地、同步、离线
    frame = parse(text, history=history, previous_state=policy_state)

详见本目录 README.md 与 docs/architecture/semantic-understanding.md。
"""
from .analyzer import (
    from_existing_analysis,
    merge_model_payload,
    parse,
    understand,
)
from .prompts import (
    ANALYSIS_EXTENSION_PROMPT,
    STANDALONE_SYSTEM_PROMPT,
    build_merged_analysis_messages,
    build_standalone_messages,
    extend_system_prompt,
    split_analysis_payload,
)
from .schemas import (
    INTENT_LABELS_ZH,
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
    WillEvent,
)

__all__ = [
    "understand", "parse", "from_existing_analysis", "merge_model_payload",
    "SemanticFrame", "Subject", "SubjectKind", "Event", "Fact",
    "InferredEmotion", "SurfaceEmotion", "CommunicativeIntent", "DialogueAct",
    "Preference", "ContextRelation", "Correction", "Uncertainty", "WillEvent",
    "RhetoricalFlag", "INTENT_LABELS_ZH",
    "ANALYSIS_EXTENSION_PROMPT", "STANDALONE_SYSTEM_PROMPT",
    "build_merged_analysis_messages", "build_standalone_messages",
    "extend_system_prompt", "split_analysis_payload",
]