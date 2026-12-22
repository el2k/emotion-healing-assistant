# -*- coding: utf-8 -*-
"""少量、相关、可替换语义评分器的记忆检索。"""
from __future__ import annotations

import re
from abc import ABC, abstractmethod

from .repository import MemoryRepository
from .schemas import (
    MemoryRecord,
    MemoryStatus,
    MemoryType,
    RetrievalRequest,
    RetrievalResult,
    ScoredMemory,
    Visibility,
)

_STOP_PHRASES = (
    "用户", "明确", "说明", "当前", "已经", "消息", "之后", "可在", "相关", "无需",
    "强行", "追问", "待跟进", "时间", "事实", "旧任职信息", "不再是",
)
_STOP_CHARS = set("我的你他她它了在是有和很吗呢啊呀吧哦这那只个被与及或都也就还")


def _normalize(text: str) -> str:
    value = re.sub(r"\s+", "", text.casefold())
    for phrase in _STOP_PHRASES:
        value = value.replace(phrase, "")
    return value


def _tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for segment in re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", _normalize(text)):
        if re.fullmatch(r"[a-z0-9]+", segment):
            if len(segment) >= 2:
                tokens.add(segment)
            continue
        if len(segment) <= 8:
            tokens.add(segment)
        tokens.update(segment[index:index + 2] for index in range(len(segment) - 1))
        tokens.update(char for char in segment if char not in _STOP_CHARS)
    return tokens


class SemanticScorer(ABC):
    """可替换语义接口；实现不得绕过 RetrievalRequest 的隔离与状态过滤。"""

    @abstractmethod
    def score(self, query_text: str, record: MemoryRecord) -> float:
        """返回 0..1 的相关度；无外部依赖实现见 LocalLexicalScorer。"""
        raise NotImplementedError


class LocalLexicalScorer(SemanticScorer):
    """中文 unigram/bigram + 英文词项的轻量实现，不下载模型。"""

    def score(self, query_text: str, record: MemoryRecord) -> float:
        query_tokens = _tokens(query_text)
        if not query_tokens:
            return 0.0
        search_text = f"{record.subject} {record.predicate} {record.value} {record.summary}"
        document_tokens = _tokens(search_text)
        overlap = query_tokens & document_tokens
        if not overlap:
            return 0.0

        coverage = len(overlap) / max(1, min(len(query_tokens), 8))
        precision = len(overlap) / max(1, min(len(document_tokens), 24))
        lexical = min(1.0, 0.78 * coverage + 0.22 * precision)

        normalized_query = _normalize(query_text)
        entity_values = [record.value]
        if ":" in record.subject:
            entity_values.append(record.subject.split(":", 1)[1])
        for entity in entity_values:
            normalized_entity = _normalize(entity)
            if len(normalized_entity) >= 2 and normalized_entity in normalized_query:
                lexical = max(lexical, 0.96)
        return max(0.0, min(1.0, lexical))


def _recency(record: MemoryRecord, request: RetrievalRequest) -> float:
    reference = record.occurred_at or record.created_at
    age_days = max(0.0, (request.now - reference).total_seconds() / 86400)
    half_life = {
        MemoryType.USER_FACT: 3650,
        MemoryType.PREFERENCE: 365,
        MemoryType.RELATIONSHIP: 3650,
        MemoryType.EVENT: 60,
        MemoryType.OPEN_LOOP: 45,
        MemoryType.SESSION_SUMMARY: 14,
    }[record.memory_type]
    value = 0.5 ** (age_days / half_life)
    if record.memory_type == MemoryType.OPEN_LOOP and record.occurred_at:
        days_to_event = (record.occurred_at - request.now).total_seconds() / 86400
        if 0 <= days_to_event <= 7:
            value = max(value, 1.0 - days_to_event / 14)
    return max(0.0, min(1.0, value))


def _deduplicate_shared(rows: list[MemoryRecord], request: RetrievalRequest) -> list[MemoryRecord]:
    """本角色自己的新事实优先；不同来源角色的共享单值事实只保留最新版本。"""
    own_slots = {
        (row.memory_type, row.subject, row.predicate)
        for row in rows
        if row.persona_id == request.scope.persona_id and row.memory_type == MemoryType.USER_FACT
    }
    chosen_shared: dict[tuple, MemoryRecord] = {}
    result = []
    for row in rows:
        shared_elsewhere = row.persona_id != request.scope.persona_id
        if not shared_elsewhere:
            result.append(row)
            continue
        slot = (row.memory_type, row.subject, row.predicate)
        if slot in own_slots:
            continue
        previous = chosen_shared.get(slot)
        if previous is None or (row.created_at, row.memory_id) > (previous.created_at, previous.memory_id):
            chosen_shared[slot] = row
    result.extend(chosen_shared.values())
    return result


class MemoryRetriever:
    def __init__(
        self,
        repository: MemoryRepository,
        semantic_scorer: SemanticScorer | None = None,
    ) -> None:
        self.repository = repository
        self.semantic_scorer = semantic_scorer or LocalLexicalScorer()

    def retrieve(self, request: RetrievalRequest) -> RetrievalResult:
        if request.limit == 0 or not request.query_text.strip():
            return RetrievalResult(generated_at=request.now)

        self.repository.expire(request.scope, request.now)
        rows = self.repository.list(
            request.scope,
            include_shared=request.include_shared,
            include_inactive=False,
        )
        rows = _deduplicate_shared(rows, request)
        scored: list[ScoredMemory] = []
        for record in rows:
            if (
                record.status != MemoryStatus.ACTIVE
                or record.user_id != request.scope.user_id
                or record.subject in request.superseding_subjects
                or (record.valid_until is not None and record.valid_until <= request.now)
                or record.confidence < request.min_confidence
                or (request.memory_types and record.memory_type not in request.memory_types)
            ):
                continue
            if (
                record.persona_id != request.scope.persona_id
                and (record.visibility != Visibility.SHARED
                     or record.memory_type != MemoryType.USER_FACT)
            ):
                continue

            relevance = max(0.0, min(1.0, self.semantic_scorer.score(request.query_text, record)))
            if relevance < 0.06:
                continue
            temporal = _recency(record, request)
            repeat_penalty = min(0.35, 0.07 * record.access_count)
            if record.last_accessed_at:
                hours = max(0.0, (request.now - record.last_accessed_at).total_seconds() / 3600)
                if hours < 24:
                    repeat_penalty += 0.04
            followup_bonus = 0.04 if record.memory_type == MemoryType.OPEN_LOOP else 0.0
            final_score = (
                0.58 * relevance
                + 0.14 * temporal
                + 0.14 * record.importance
                + 0.10 * record.confidence
                + followup_bonus
                - repeat_penalty
            )
            scored.append(ScoredMemory(
                memory=record,
                score=round(final_score, 6),
                relevance=round(relevance, 6),
                shared_from_other_persona=record.persona_id != request.scope.persona_id,
            ))

        scored.sort(key=lambda item: (
            -item.score,
            -item.memory.importance,
            -item.memory.created_at.timestamp(),
            item.memory.memory_id,
        ))
        selected = scored[:request.limit]
        self.repository.mark_accessed(
            request.scope, [item.memory.memory_id for item in selected], request.now
        )
        for item in selected:
            item.memory = item.memory.model_copy(update={
                "last_accessed_at": request.now,
                "access_count": item.memory.access_count + 1,
            })
        return RetrievalResult(items=selected, generated_at=request.now)


def retrieve(repository: MemoryRepository, request: RetrievalRequest) -> RetrievalResult:
    return MemoryRetriever(repository).retrieve(request)
