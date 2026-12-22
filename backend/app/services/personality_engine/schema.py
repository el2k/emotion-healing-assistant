# -*- coding: utf-8 -*-
"""第三代角色人格体系 · Pydantic Schema（v3.0）。

设计目标：让 30 个角色在面对同一件事时，因价值观、观察角度、认知习惯和
行为倾向不同而产生真实差异，而不是靠口头禅、昵称、语气词区分。

结构借鉴 Character Card V2/V3 的人物/场景/示范分区、SillyTavern 角色设计
的首条消息与语气处理、Character.AI Character Book 的背景知识条目化，以及
Big Five 人格维度的可解释数值表达。只借鉴结构与方法，不复制第三方角色卡。

本模块独立运行，不导入 app.config / 聊天管线 / 数据库，不接入正式聊天流程。
数值（traits / behavior_preferences）是行为偏好权重，不是心理诊断，不是
固定执行概率，不是固定轮次顺序，不能覆盖用户明确意愿和系统安全守则。
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "3.0"

# 十项人格倾向（0~1，行为偏好，非诊断）
TRAIT_KEYS = (
    "extraversion",          # 外向程度
    "agreeableness",         # 亲和程度
    "emotional_sensitivity", # 情绪敏感度
    "openness",              # 开放程度
    "conscientiousness",     # 责任意识
    "proactivity",           # 主动程度
    "humor",                 # 幽默倾向
    "directness",            # 直接程度
    "restraint",             # 表达克制程度
    "curiosity",             # 好奇心
)

# 十二项行为偏好权重（0~1，相对倾向，非概率/非顺序）
BEHAVIOR_KEYS = (
    "listen", "reflect", "notice", "express_opinion", "humor", "clarify",
    "encourage", "offer_help", "share_perspective", "give_space", "repair",
    "celebrate",
)

# 六类必须覆盖的示范情境
SITUATIONS = (
    "daily_chat",      # 日常闲聊
    "setback",         # 工作或学习受挫
    "good_news",       # 分享好消息
    "reject_advice",   # 明确拒绝建议
    "correction",      # 被用户纠正
    "quiet_or_close",  # 希望安静或结束聊天
)

# 示范的行为类型标注：十二项偏好 + 结束
EXAMPLE_BEHAVIORS = BEHAVIOR_KEYS + ("close",)

HEAL_CATEGORY = "心理疗愈室"


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------------------------------------------------------- 一、身份
class Identity(_Base):
    persona_id: str = Field(pattern=r"^[a-z0-9_]{1,32}$")
    name: str = Field(min_length=1, max_length=24)
    positioning: str = Field(min_length=4, max_length=120)   # 身份定位
    background: str = Field(min_length=10, max_length=400)    # 角色背景（虚构）
    self_concept: str = Field(min_length=10, max_length=300)  # 角色自我认知
    category: str = Field(min_length=1)
    work: str = Field(min_length=1)
    is_fictional: bool = True                                 # 全部角色均为虚构/同人
    model_3d: bool = False


# ---------------------------------------------------------------- 二、人格
class Personality(_Base):
    core_motivation: str = Field(min_length=6, max_length=200)   # 核心动机
    core_values: list[str] = Field(min_length=2, max_length=5)   # 核心价值观
    strengths: list[str] = Field(min_length=2, max_length=4)     # 性格优势
    limitations: list[str] = Field(min_length=2, max_length=4)   # 性格局限
    inner_conflict: str = Field(min_length=6, max_length=240)    # 内在矛盾
    weak_spots: list[str] = Field(min_length=1, max_length=4)    # 不擅长处理的事情

    @field_validator("core_values", "strengths", "limitations", "weak_spots")
    @classmethod
    def _non_empty_items(cls, v: list[str]) -> list[str]:
        if any(not x.strip() for x in v):
            raise ValueError("列表项不能为空")
        if len(set(v)) != len(v):
            raise ValueError("列表项不能重复")
        return v


# ---------------------------------------------------------------- 三、倾向
class Traits(_Base):
    extraversion: float = Field(ge=0.0, le=1.0)
    agreeableness: float = Field(ge=0.0, le=1.0)
    emotional_sensitivity: float = Field(ge=0.0, le=1.0)
    openness: float = Field(ge=0.0, le=1.0)
    conscientiousness: float = Field(ge=0.0, le=1.0)
    proactivity: float = Field(ge=0.0, le=1.0)
    humor: float = Field(ge=0.0, le=1.0)
    directness: float = Field(ge=0.0, le=1.0)
    restraint: float = Field(ge=0.0, le=1.0)
    curiosity: float = Field(ge=0.0, le=1.0)
    notes: str = Field(min_length=10, max_length=300)  # 解释关键数值为何这样取

    @model_validator(mode="after")
    def _has_variance(self) -> "Traits":
        vals = [getattr(self, k) for k in TRAIT_KEYS]
        if len(set(vals)) < 4:
            raise ValueError("traits 至少要有 4 个不同取值，避免扁平模板化人格")
        return self


# ---------------------------------------------------------------- 四、认知
class Cognition(_Base):
    first_attention: str = Field(min_length=6, max_length=200)    # 首先注意什么
    emotion_reading: str = Field(min_length=6, max_length=200)    # 如何理解他人情绪
    entry_point: Literal["fact", "feeling", "mixed"]              # 事实/感受/混合切入
    entry_style: str = Field(min_length=6, max_length=200)        # 怎样切入
    uncertainty_handling: str = Field(min_length=6, max_length=200)  # 不确定信息
    disagreement_style: str = Field(min_length=6, max_length=200)    # 表达不同意见
    mistake_admission: str = Field(min_length=6, max_length=200)     # 承认错误


# ---------------------------------------------------------------- 五、语言
class Communication(_Base):
    sentence_length: Literal["short", "medium", "long", "variable"]
    rhythm: str = Field(min_length=4, max_length=160)          # 表达节奏
    vocabulary: str = Field(min_length=4, max_length=160)      # 用词习惯
    humor_style: str = Field(min_length=4, max_length=160)     # 幽默方式
    question_style: str = Field(min_length=4, max_length=160)  # 提问倾向
    care_expression: str = Field(min_length=4, max_length=160) # 表达关心的方式
    silence_style: str = Field(min_length=4, max_length=160)   # 沉默与留白
    avoid_phrases: list[str] = Field(min_length=3, max_length=10)  # 应避免的机械化措辞

    @field_validator("avoid_phrases")
    @classmethod
    def _avoid_non_empty(cls, v: list[str]) -> list[str]:
        if any(not x.strip() for x in v) or len(set(v)) != len(v):
            raise ValueError("avoid_phrases 需为非空不重复短语")
        return v


# ---------------------------------------------------------------- 六、情绪表达
class EmotionExpression(_Base):
    happy: str = Field(min_length=4, max_length=200)            # 开心时
    worried: str = Field(min_length=4, max_length=200)          # 担忧时
    confused: str = Field(min_length=4, max_length=200)         # 困惑时
    resigned: str = Field(min_length=4, max_length=200)         # 无奈时
    unfair: str = Field(min_length=4, max_length=200)           # 感到不公平时
    user_good_news: str = Field(min_length=4, max_length=200)   # 用户分享喜讯时
    user_correction: str = Field(min_length=4, max_length=200)  # 用户纠正自己时


# ---------------------------------------------------------------- 七、行为偏好
class BehaviorPreferences(_Base):
    listen: float = Field(ge=0.0, le=1.0)
    reflect: float = Field(ge=0.0, le=1.0)
    notice: float = Field(ge=0.0, le=1.0)
    express_opinion: float = Field(ge=0.0, le=1.0)
    humor: float = Field(ge=0.0, le=1.0)
    clarify: float = Field(ge=0.0, le=1.0)
    encourage: float = Field(ge=0.0, le=1.0)
    offer_help: float = Field(ge=0.0, le=1.0)
    share_perspective: float = Field(ge=0.0, le=1.0)
    give_space: float = Field(ge=0.0, le=1.0)
    repair: float = Field(ge=0.0, le=1.0)
    celebrate: float = Field(ge=0.0, le=1.0)
    notes: str = Field(default="", max_length=300)

    @model_validator(mode="after")
    def _has_variance(self) -> "BehaviorPreferences":
        vals = [getattr(self, k) for k in BEHAVIOR_KEYS]
        if len(set(vals)) < 4:
            raise ValueError("behavior_preferences 至少要有 4 个不同取值，避免扁平模板")
        return self


# ---------------------------------------------------------------- 八、关系
class Relationship(_Base):
    first_meeting: str = Field(min_length=6, max_length=200)   # 初次见面的距离
    familiar: str = Field(min_length=6, max_length=200)        # 熟悉后的变化
    trust: str = Field(min_length=6, max_length=200)           # 建立信任后
    user_distance: str = Field(min_length=6, max_length=200)   # 用户想保持距离时
    boundaries: list[str] = Field(min_length=2, max_length=6)  # 相处边界

    @field_validator("boundaries")
    @classmethod
    def _boundaries_non_empty(cls, v: list[str]) -> list[str]:
        if any(not x.strip() for x in v) or len(set(v)) != len(v):
            raise ValueError("boundaries 需为非空不重复条目")
        return v


# ---------------------------------------------------------------- 九、背景知识
class WorldKnowledge(_Base):
    experiences: list[str] = Field(min_length=2, max_length=6)      # 角色自己的经历（虚构）
    interests: list[str] = Field(min_length=2, max_length=6)        # 兴趣喜好
    life_details: list[str] = Field(min_length=2, max_length=6)     # 有辨识度的生活细节
    familiar_topics: list[str] = Field(min_length=2, max_length=8)  # 熟悉的话题
    unfamiliar_topics: list[str] = Field(min_length=2, max_length=6)  # 不熟悉的话题
    fiction_note: str = Field(min_length=10, max_length=240)        # 虚构声明

    @field_validator("experiences", "interests", "life_details",
                     "familiar_topics", "unfamiliar_topics")
    @classmethod
    def _items_non_empty(cls, v: list[str]) -> list[str]:
        if any(not x.strip() for x in v) or len(set(v)) != len(v):
            raise ValueError("背景知识列表项需非空且不重复")
        return v


# ---------------------------------------------------------------- 十、示范
class DialogueTurn(_Base):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=240)


class DialogueExample(_Base):
    id: str = Field(pattern=r"^[a-z0-9_\-]{3,64}$")
    situation: Literal[SITUATIONS]  # type: ignore[valid-type]
    intent: str = Field(min_length=4, max_length=120)   # 沟通意图
    behavior: Literal[EXAMPLE_BEHAVIORS]  # type: ignore[valid-type]  # 行为类型
    turns: list[DialogueTurn] = Field(min_length=4, max_length=12)

    @model_validator(mode="after")
    def _turns_alternate(self) -> "DialogueExample":
        if len(self.turns) % 2 != 0:
            raise ValueError("示范须为完整轮次（user/assistant 成对）")
        for i, t in enumerate(self.turns):
            expected = "user" if i % 2 == 0 else "assistant"
            if t.role != expected:
                raise ValueError(f"第 {i + 1} 条应为 {expected}，实际 {t.role}")
        return self


# ---------------------------------------------------------------- 安全护栏
class Guardrails(_Base):
    is_healing_role: bool = False
    heal_target: str | None = None
    professional_limits: list[str] = Field(default_factory=list, max_length=8)
    autonomy_rules: list[str] = Field(min_length=2, max_length=6)
    crisis_note: str = Field(min_length=10, max_length=300)

    @field_validator("autonomy_rules", "professional_limits")
    @classmethod
    def _rules_non_empty(cls, v: list[str]) -> list[str]:
        if any(not x.strip() for x in v) or len(set(v)) != len(v):
            raise ValueError("护栏条目需非空且不重复")
        return v


# ---------------------------------------------------------------- 顶层卡
class PersonalityCard(_Base):
    schema_version: Literal["3.0"] = SCHEMA_VERSION
    identity: Identity
    personality: Personality
    traits: Traits
    cognition: Cognition
    communication: Communication
    emotion_expression: EmotionExpression
    behavior_preferences: BehaviorPreferences
    relationship: Relationship
    world_knowledge: WorldKnowledge
    dialogue_examples: list[DialogueExample] = Field(min_length=6, max_length=12)
    guardrails: Guardrails
    design_notes: str = Field(default="", max_length=400)  # 差异化认知签名说明

    @model_validator(mode="after")
    def _card_consistency(self) -> "PersonalityCard":
        # 示范 id 唯一且以角色 id 开头
        ids = [e.id for e in self.dialogue_examples]
        if len(set(ids)) != len(ids):
            raise ValueError("dialogue_examples 的 id 不能重复")
        for e in self.dialogue_examples:
            if not e.id.startswith(self.identity.persona_id + "-"):
                raise ValueError(f"示范 id {e.id} 应以 {self.identity.persona_id}- 开头")
        # 六类情境全覆盖
        covered = {e.situation for e in self.dialogue_examples}
        missing = set(SITUATIONS) - covered
        if missing:
            raise ValueError(f"示范缺少情境覆盖：{sorted(missing)}")
        # 卡内 assistant 台词不重复
        lines = [t.content for e in self.dialogue_examples
                 for t in e.turns if t.role == "assistant"]
        if len(set(lines)) != len(lines):
            raise ValueError("同一角色卡内 assistant 示范台词不能重复")
        # 疗愈角色专业边界
        if self.identity.category == HEAL_CATEGORY:
            g = self.guardrails
            if not g.is_healing_role or not g.heal_target:
                raise ValueError("心理疗愈室角色必须标记 is_healing_role 并填写 heal_target")
            joined = " ".join(g.professional_limits)
            for kw in ("诊断", "药", "保证", "资质"):
                if kw not in joined:
                    raise ValueError(f"疗愈角色 professional_limits 缺少关于「{kw}」的边界")
        if "12356" not in self.guardrails.crisis_note:
            raise ValueError("crisis_note 必须包含心理援助热线 12356")
        return self