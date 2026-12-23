# -*- coding: utf-8 -*-
"""第三代角色人格引擎（P0-C）。

人格数据定义、加载与校验，供 dialogue_engine 进行逐轮决策。
对外接口：
    load_personality(persona_id) -> PersonalityCard
    validate_personality(data)   -> PersonalityCard
    list_personalities()         -> list[dict]
    load_all() / validate_all()  -> 全库加载与交叉校验
"""
from .loader import clear_cache, drafts_dir, list_personalities, load_all, load_personality
from .schema import (
    BEHAVIOR_KEYS,
    EXAMPLE_BEHAVIORS,
    HEAL_CATEGORY,
    SCHEMA_VERSION,
    SITUATIONS,
    TRAIT_KEYS,
    BehaviorPreferences,
    Cognition,
    Communication,
    DialogueExample,
    DialogueTurn,
    EmotionExpression,
    Guardrails,
    Identity,
    Personality,
    PersonalityCard,
    Relationship,
    Traits,
    WorldKnowledge,
)
from .validator import ValidationReport, validate_all, validate_personality

__all__ = [
    "load_personality", "validate_personality", "list_personalities",
    "load_all", "validate_all", "clear_cache", "drafts_dir",
    "PersonalityCard", "Identity", "Personality", "Traits", "Cognition",
    "Communication", "EmotionExpression", "BehaviorPreferences", "Relationship",
    "WorldKnowledge", "DialogueExample", "DialogueTurn", "Guardrails",
    "ValidationReport", "SCHEMA_VERSION", "TRAIT_KEYS", "BEHAVIOR_KEYS",
    "SITUATIONS", "EXAMPLE_BEHAVIORS", "HEAL_CATEGORY",
]