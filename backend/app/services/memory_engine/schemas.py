# -*- coding: utf-8 -*-
"""第二代角色记忆的稳定接口模型。

本模块只依赖 Pydantic，不导入生产数据库、配置或聊天服务。所有时间必须是带时区
的时间，并在模型边界统一转换为 UTC，避免 naive datetime 混用。
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("记忆时间必须包含时区")
    return value.astimezone(timezone.utc)


class MemoryType(str, Enum):
    USER_FACT = "user_fact"
    EVENT = "event"
    PREFERENCE = "preference"
    RELATIONSHIP = "relationship"
    OPEN_LOOP = "open_loop"
    SESSION_SUMMARY = "session_summary"


class MemoryStatus(str, Enum):
    ACTIVE = "active"
    CORRECTED = "corrected"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    EXPIRED = "expired"
    DELETED = "deleted"


class ChangeOperation(str, Enum):
    ASSERT = "assert"
    CORRECT = "correct"
    CANCEL = "cancel"
    COMPLETE = "complete"


class Visibility(str, Enum):
    PRIVATE = "private"
    SHARED = "shared"


class Sensitivity(str, Enum):
    NORMAL = "normal"
    SENSITIVE = "sensitive"
    RESTRICTED = "restricted"


class MemoryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, use_enum_values=False)


class MemoryScope(MemoryModel):
    user_id: int = Field(gt=0)
    persona_id: str = Field(min_length=1, max_length=64)


class SourceReference(MemoryModel):
    source_session_id: int = Field(gt=0)
    source_message_id: int = Field(gt=0)
    source_text_excerpt: str = Field(default="", max_length=240)


class DialogueTurn(MemoryModel):
    role: Literal["user", "assistant", "system", "tool"]
    content: str = Field(default="", max_length=8000)
    message_id: int | None = Field(default=None, gt=0)


class MemoryCandidate(MemoryModel):
    memory_type: MemoryType
    subject: str = Field(min_length=1, max_length=120)
    predicate: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=500)
    summary: str = Field(min_length=1, max_length=500)
    source_text_excerpt: str = Field(default="", max_length=240)
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    importance: float = Field(default=0.6, ge=0.0, le=1.0)
    occurred_at: datetime | None = None
    valid_until: datetime | None = None
    operation: ChangeOperation = ChangeOperation.ASSERT
    target_memory_id: str | None = None
    visibility: Visibility = Visibility.PRIVATE
    sensitivity: Sensitivity = Sensitivity.NORMAL
    # 取消/完成待办时通常只关闭旧记录，不新增一条仍然 active 的待办。
    persist: bool = True

    @field_validator("occurred_at", "valid_until")
    @classmethod
    def _normalize_datetimes(cls, value: datetime | None) -> datetime | None:
        return as_utc(value) if value is not None else None

    @model_validator(mode="after")
    def _sharing_is_limited_to_user_facts(self):
        if self.visibility == Visibility.SHARED and self.memory_type != MemoryType.USER_FACT:
            raise ValueError("只有用户事实可以显式跨角色共享")
        return self


class MemoryRecord(MemoryModel):
    memory_id: str = Field(min_length=8, max_length=64)
    user_id: int = Field(gt=0)
    persona_id: str = Field(min_length=1, max_length=64)
    memory_type: MemoryType
    subject: str = Field(min_length=1, max_length=120)
    predicate: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=500)
    summary: str = Field(min_length=1, max_length=500)
    source_session_id: int = Field(gt=0)
    source_message_id: int = Field(gt=0)
    source_text_excerpt: str = Field(default="", max_length=240)
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    importance: float = Field(default=0.6, ge=0.0, le=1.0)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    occurred_at: datetime | None = None
    last_accessed_at: datetime | None = None
    valid_until: datetime | None = None
    status: MemoryStatus = MemoryStatus.ACTIVE
    supersedes_id: str | None = None
    visibility: Visibility = Visibility.PRIVATE
    sensitivity: Sensitivity = Sensitivity.NORMAL
    access_count: int = Field(default=0, ge=0)
    invalidation_reason: str = Field(default="", max_length=200)

    @field_validator(
        "created_at", "updated_at", "occurred_at", "last_accessed_at", "valid_until"
    )
    @classmethod
    def _normalize_datetimes(cls, value: datetime | None) -> datetime | None:
        return as_utc(value) if value is not None else None

    @model_validator(mode="after")
    def _validate_scope_and_version(self):
        if self.visibility == Visibility.SHARED and self.memory_type != MemoryType.USER_FACT:
            raise ValueError("只有用户事实可以显式跨角色共享")
        if self.supersedes_id == self.memory_id:
            raise ValueError("记忆不能取代自身")
        if self.status != MemoryStatus.ACTIVE and self.supersedes_id is None:
            # 允许独立的取消/完成历史记录；这里不做额外限制。
            pass
        return self

    @property
    def scope(self) -> MemoryScope:
        return MemoryScope(user_id=self.user_id, persona_id=self.persona_id)


class ExtractionRequest(MemoryModel):
    scope: MemoryScope
    source: SourceReference
    text: str = Field(default="", max_length=8000)
    role: Literal["user", "assistant", "system", "tool"] = "user"
    history: list[DialogueTurn] = Field(default_factory=list, max_length=30)
    now: datetime = Field(default_factory=utc_now)

    @field_validator("now")
    @classmethod
    def _normalize_now(cls, value: datetime) -> datetime:
        return as_utc(value)


class ConsolidationRequest(MemoryModel):
    scope: MemoryScope
    source: SourceReference
    candidates: list[MemoryCandidate] = Field(default_factory=list, max_length=24)
    now: datetime = Field(default_factory=utc_now)
    allow_sensitive: bool = False

    @field_validator("now")
    @classmethod
    def _normalize_now(cls, value: datetime) -> datetime:
        return as_utc(value)


class StateTransition(MemoryModel):
    memory_id: str
    status: MemoryStatus
    at: datetime
    reason: str = Field(default="", max_length=200)

    @field_validator("at")
    @classmethod
    def _normalize_at(cls, value: datetime) -> datetime:
        return as_utc(value)

    @field_validator("status")
    @classmethod
    def _must_be_terminal_or_inactive(cls, value: MemoryStatus) -> MemoryStatus:
        if value == MemoryStatus.ACTIVE:
            raise ValueError("状态变更不能用于把旧记录恢复为 active")
        return value


class WriteBatch(MemoryModel):
    """仓储原子写入单位：新增版本与旧版本失效必须在同一批完成。"""

    scope: MemoryScope
    upserts: list[MemoryRecord] = Field(default_factory=list)
    transitions: list[StateTransition] = Field(default_factory=list)


class ConsolidationResult(MemoryModel):
    created: list[MemoryRecord] = Field(default_factory=list)
    invalidated_ids: list[str] = Field(default_factory=list)
    skipped_ids: list[str] = Field(default_factory=list)
    rejected_reasons: list[str] = Field(default_factory=list)


class RetrievalRequest(MemoryModel):
    scope: MemoryScope
    query_text: str = Field(default="", max_length=2000)
    memory_types: list[MemoryType] = Field(default_factory=list)
    limit: int = Field(default=4, ge=0, le=6)
    now: datetime = Field(default_factory=utc_now)
    include_shared: bool = True
    min_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    # 本轮尚未落库的更正/取消主题；用于生成回复前遮蔽旧版本。
    superseding_subjects: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("now")
    @classmethod
    def _normalize_now(cls, value: datetime) -> datetime:
        return as_utc(value)


class ScoredMemory(MemoryModel):
    memory: MemoryRecord
    score: float
    relevance: float
    shared_from_other_persona: bool = False


class RetrievalResult(MemoryModel):
    items: list[ScoredMemory] = Field(default_factory=list)
    generated_at: datetime

    @field_validator("generated_at")
    @classmethod
    def _normalize_generated_at(cls, value: datetime) -> datetime:
        return as_utc(value)

    @property
    def records(self) -> list[MemoryRecord]:
        return [item.memory for item in self.items]


class InvalidationRequest(MemoryModel):
    scope: MemoryScope
    memory_id: str
    status: MemoryStatus = MemoryStatus.DELETED
    reason: str = Field(default="用户主动失效", max_length=200)
    cascade_versions: bool = True
    now: datetime = Field(default_factory=utc_now)

    @field_validator("now")
    @classmethod
    def _normalize_now(cls, value: datetime) -> datetime:
        return as_utc(value)

    @field_validator("status")
    @classmethod
    def _cannot_reactivate(cls, value: MemoryStatus) -> MemoryStatus:
        if value == MemoryStatus.ACTIVE:
            raise ValueError("invalidate 不能恢复记忆")
        return value


class DeleteMemoryRequest(MemoryModel):
    scope: MemoryScope
    memory_id: str
    cascade_versions: bool = True


class DeleteBySourceRequest(MemoryModel):
    scope: MemoryScope
    source_session_id: int | None = Field(default=None, gt=0)
    source_message_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _requires_a_source(self):
        if self.source_session_id is None and self.source_message_id is None:
            raise ValueError("至少提供来源会话或来源消息之一")
        return self


class MutationResult(MemoryModel):
    affected_ids: list[str] = Field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.affected_ids)


class MemoryContext(MemoryModel):
    text: str = ""
    memory_ids: list[str] = Field(default_factory=list)
    confirmed_count: int = 0
    pending_count: int = 0
    historical_count: int = 0


class IngestionResult(MemoryModel):
    candidates: list[MemoryCandidate] = Field(default_factory=list)
    consolidation: ConsolidationResult


class SessionSummaryRequest(MemoryModel):
    scope: MemoryScope
    source: SourceReference
    messages: list[DialogueTurn] = Field(default_factory=list, max_length=60)
    unresolved_topics: list[str] = Field(default_factory=list, max_length=6)
    now: datetime = Field(default_factory=utc_now)

    @field_validator("now")
    @classmethod
    def _normalize_now(cls, value: datetime) -> datetime:
        return as_utc(value)
