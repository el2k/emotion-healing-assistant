# -*- coding: utf-8 -*-
"""语义帧（SemanticFrame）数据契约。

设计原则：
- 事实与推测分离：explicit_facts 只允许用户亲口陈述（source 为 Literal 约束，
  模型推测在 schema 层面就写不进来）；inferred_emotions 永远 is_speculation=True。
- 意愿只反映用户明确表达：advice_preference 等字段不是"授权"，授权由下游
  行为决策引擎（dialog_policy 及其后继）结合风险与会话状态决定。
- 危机信号只增不减：high_risk 为透传字段，语义层不清除、不降级。
- 所有枚举值稳定（英文小写），中文展示名走 INTENT_LABELS_ZH，避免 JSON 契约漂移。
"""
from __future__ import annotations

from enum import Enum
from math import isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ...emotion.lexicon import EMOTION_TYPES, POLARITY_BY_TYPE


class SubjectKind(str, Enum):
    """事件经历者类别。"""
    SELF = "self"            # 用户本人
    OTHER = "other"          # 其他人（朋友/同事/家人等）
    QUOTED = "quoted"        # 引用内容中的主体
    FICTIONAL = "fictional"  # 虚构情境（小说/故事/游戏/梦境）
    MIXED = "mixed"          # 本人与他人事件交织
    UNKNOWN = "unknown"      # 无法判断


class CommunicativeIntent(str, Enum):
    """用户真实沟通意图（12 类 + unknown）。"""
    LISTEN = "listen"                # 倾诉
    SHARE = "share"                  # 分享
    SEEK_ADVICE = "seek_advice"      # 寻求建议
    SEEK_VALIDATION = "seek_validation"  # 寻求认可
    CHITCHAT = "chitchat"            # 闲聊
    VENT = "vent"                    # 吐槽
    SEEK_INFO = "seek_info"          # 寻求信息
    CORRECTION = "correction"        # 纠正
    REFUSE = "refuse"                # 拒绝
    SWITCH_TOPIC = "switch_topic"    # 换话题
    END_CHAT = "end_chat"            # 结束聊天
    QUIET_COMPANY = "quiet_company"  # 安静陪伴
    UNKNOWN = "unknown"


INTENT_LABELS_ZH = {
    CommunicativeIntent.LISTEN: "倾诉",
    CommunicativeIntent.SHARE: "分享",
    CommunicativeIntent.SEEK_ADVICE: "寻求建议",
    CommunicativeIntent.SEEK_VALIDATION: "寻求认可",
    CommunicativeIntent.CHITCHAT: "闲聊",
    CommunicativeIntent.VENT: "吐槽",
    CommunicativeIntent.SEEK_INFO: "寻求信息",
    CommunicativeIntent.CORRECTION: "纠正",
    CommunicativeIntent.REFUSE: "拒绝",
    CommunicativeIntent.SWITCH_TOPIC: "换话题",
    CommunicativeIntent.END_CHAT: "结束聊天",
    CommunicativeIntent.QUIET_COMPANY: "安静陪伴",
    CommunicativeIntent.UNKNOWN: "未知",
}


class DialogueAct(str, Enum):
    """与现有 emotion/dialog_policy 词表兼容的粗粒度行为信号。"""
    LISTEN = "listen"
    REPAIR = "repair"
    CLOSE = "close"
    CELEBRATE = "celebrate"
    CHAT = "chat"
    HELP = "help"
    UNKNOWN = "unknown"


class Preference(str, Enum):
    """用户明确意愿。unknown 表示本轮未见明确表达（可能继承上一轮状态）。"""
    UNKNOWN = "unknown"
    ALLOWED = "allowed"
    DECLINED = "declined"


class ContextRelation(str, Enum):
    """当前消息与前文的关系。"""
    CONTINUATION = "continuation"  # 延续同一话题
    SUPPLEMENT = "supplement"      # 补充细节/焦点转移
    CORRECTION = "correction"      # 纠正前文理解
    CONTRAST = "contrast"          # 转折（含意愿反转）
    NEW_TOPIC = "new_topic"        # 新话题
    UNKNOWN = "unknown"


class RhetoricalFlag(str, Enum):
    """表层语气与真实情绪可能不一致的修辞信号（均为推测性标记）。"""
    SARCASM = "sarcasm"                    # 反讽
    SELF_DEPRECATION = "self_deprecation"  # 自嘲
    FORCED_POSITIVE = "forced_positive"    # 强颜欢笑
    MASKING = "masking"                    # 情绪掩饰
    MIXED_EMOTIONS = "mixed_emotions"      # 混合情绪


class Subject(BaseModel):
    """事件主体。label 为人可读指称，evidence 为判定依据（原文片段）。"""
    kind: SubjectKind = SubjectKind.UNKNOWN
    label: str = ""
    evidence: str = ""


class Event(BaseModel):
    """事件骨架。只记录用户说出的内容，不补写未提供的细节。"""
    summary: str = ""
    actor: str | None = None          # 施事者（如"领导"）
    experiencer: str | None = None    # 经历者（如"用户本人"/"朋友"）
    hypothetical: bool = False        # 假设/虚构情境
    negated: bool = False             # 用户否定了该事件（"我没有取消面试"）
    quoted: bool = False              # 含引用内容


class Fact(BaseModel):
    """明确事实：只能来自用户亲口陈述。source 用 Literal 锁死，推测写不进来。"""
    text: str = Field(min_length=1, max_length=200)
    subject_kind: SubjectKind = SubjectKind.SELF
    source: Literal["user_statement", "quoted_user_statement"] = "user_statement"
    negated: bool = False


class InferredEmotion(BaseModel):
    """潜在情绪：永远是推测。is_speculation 用 Literal[True] 锁死。"""
    emotion: str
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    basis: str = Field(min_length=1, max_length=200)
    is_speculation: Literal[True] = True

    @field_validator("emotion")
    @classmethod
    def _known_emotion(cls, v: str) -> str:
        return v if v in EMOTION_TYPES else "中性"

    @field_validator("confidence")
    @classmethod
    def _cap_confidence(cls, v: float) -> float:
        # 推测不允许"确定"：上限 0.9，给下游保留怀疑空间
        return min(v, 0.9)


class SurfaceEmotion(BaseModel):
    """表层情绪：字面表达的情绪。masked=True 时不可直接用于行为决策。"""
    type: str = "中性"
    polarity: str = "neutral"
    intensity: float = Field(default=0.0, ge=0.0, le=1.0)
    masked: bool = False

    @field_validator("type")
    @classmethod
    def _known_type(cls, v: str) -> str:
        return v if v in EMOTION_TYPES else "中性"

    @model_validator(mode="after")
    def _derive_polarity(self) -> "SurfaceEmotion":
        self.polarity = POLARITY_BY_TYPE[self.type]
        return self


class Correction(BaseModel):
    """用户纠正。JSON 键沿用现有 dialog_policy 的 from/to 口径。"""
    model_config = ConfigDict(populate_by_name=True)
    from_text: str = Field(alias="from", min_length=1, max_length=60)
    to_text: str = Field(alias="to", min_length=1, max_length=60)


class Uncertainty(BaseModel):
    """不确定性记录：关于哪个字段、为什么不确定。"""
    about: str = Field(min_length=1, max_length=60)
    reason: str = Field(min_length=1, max_length=200)


class WillEvent(BaseModel):
    """本轮检测到的明确意愿表达（含位置，供下游复核"最后意愿优先"）。"""
    kind: Literal["advice", "question", "silence", "topic"]
    polarity: Literal["allowed", "declined"]
    position: int = -1
    text: str = ""


class SemanticFrame(BaseModel):
    """一条用户消息的结构化语义理解结果。

    只负责理解：不包含回复文本、不授权工具/建议/记忆写入。
    下游行为决策引擎结合风险、会话状态与本帧做最终决定。
    """
    model_config = ConfigDict(populate_by_name=True, use_enum_values=False)

    version: int = 1
    subject: Subject = Field(default_factory=Subject)
    event: Event = Field(default_factory=Event)
    explicit_facts: list[Fact] = Field(default_factory=list)
    subjective_evaluations: list[str] = Field(default_factory=list)
    inferred_emotions: list[InferredEmotion] = Field(default_factory=list)
    surface_emotion: SurfaceEmotion = Field(default_factory=SurfaceEmotion)
    communicative_intent: CommunicativeIntent = CommunicativeIntent.UNKNOWN
    dialogue_act: DialogueAct = DialogueAct.UNKNOWN
    advice_preference: Preference = Preference.UNKNOWN
    question_preference: Preference = Preference.UNKNOWN
    silence_requested: bool = False
    topic: str = "general"
    topic_refused: bool = False
    context_relation: ContextRelation = ContextRelation.UNKNOWN
    correction: Correction | None = None
    new_information: list[str] = Field(default_factory=list)
    uncertainties: list[Uncertainty] = Field(default_factory=list)
    confidence: float = 0.5  # 非法值由校验器钳制到 [0,1]，不直接拒绝

    # ---- 扩展字段（超出任务最小集合，供下游决策与排查使用）----
    rhetorical_flags: list[RhetoricalFlag] = Field(default_factory=list)
    focus_shift: bool = False            # 焦点从他人事件转向用户自身反应
    preference_shift: bool = False       # 本轮意愿相对上一轮发生反转
    explicit_wills: list[WillEvent] = Field(default_factory=list)
    high_risk: list[str] = Field(default_factory=list)  # 危机信号透传，只增不减
    source: Literal["rule", "merged", "llm"] = "rule"
    model: str = ""                      # 独立 LLM 调用时的实际模型（供用量记录）
    usage: dict = Field(default_factory=dict)

    @field_validator("confidence")
    @classmethod
    def _clamp_confidence(cls, v: float) -> float:
        if not isfinite(v):
            return 0.5
        return max(0.0, min(1.0, v))

    @field_validator("new_information", "subjective_evaluations")
    @classmethod
    def _dedupe_str_list(cls, v: list[str]) -> list[str]:
        seen, out = set(), []
        for item in v:
            item = (item or "").strip()
            if item and item not in seen:
                seen.add(item)
                out.append(item[:200])
        return out[:5]

    @model_validator(mode="after")
    def _dedupe_and_bound(self) -> "SemanticFrame":
        # 潜在情绪按情绪名去重，保留置信度最高的一条
        best: dict[str, InferredEmotion] = {}
        for item in self.inferred_emotions:
            if item.emotion not in best or item.confidence > best[item.emotion].confidence:
                best[item.emotion] = item
        self.inferred_emotions = list(best.values())[:4]
        # 事实按文本去重
        seen, facts = set(), []
        for fact in self.explicit_facts:
            if fact.text not in seen:
                seen.add(fact.text)
                facts.append(fact)
        self.explicit_facts = facts[:8]
        self.uncertainties = self.uncertainties[:8]
        self.explicit_wills = self.explicit_wills[:12]
        return self

    def to_dict(self) -> dict:
        """JSON 序列化（correction 使用 from/to 别名，兼容现有 policy_state 口径）。"""
        return self.model_dump(mode="json", by_alias=True)


# ---- 意图 → 粗粒度行为信号映射（与现有 dialogue_act 词表对齐）----
INTENT_TO_ACT = {
    CommunicativeIntent.LISTEN: DialogueAct.LISTEN,
    CommunicativeIntent.VENT: DialogueAct.LISTEN,
    CommunicativeIntent.SEEK_VALIDATION: DialogueAct.LISTEN,
    CommunicativeIntent.QUIET_COMPANY: DialogueAct.LISTEN,
    CommunicativeIntent.REFUSE: DialogueAct.LISTEN,
    CommunicativeIntent.SHARE: DialogueAct.CELEBRATE,
    CommunicativeIntent.SEEK_ADVICE: DialogueAct.HELP,
    CommunicativeIntent.SEEK_INFO: DialogueAct.HELP,
    CommunicativeIntent.CORRECTION: DialogueAct.REPAIR,
    CommunicativeIntent.END_CHAT: DialogueAct.CLOSE,
    CommunicativeIntent.SWITCH_TOPIC: DialogueAct.CHAT,
    CommunicativeIntent.CHITCHAT: DialogueAct.CHAT,
    CommunicativeIntent.UNKNOWN: DialogueAct.UNKNOWN,
}

ACT_TO_INTENT = {
    DialogueAct.LISTEN: CommunicativeIntent.LISTEN,
    DialogueAct.REPAIR: CommunicativeIntent.CORRECTION,
    DialogueAct.CLOSE: CommunicativeIntent.END_CHAT,
    DialogueAct.CELEBRATE: CommunicativeIntent.SHARE,
    DialogueAct.CHAT: CommunicativeIntent.CHITCHAT,
    DialogueAct.HELP: CommunicativeIntent.SEEK_ADVICE,
}