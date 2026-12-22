# -*- coding: utf-8 -*-
"""候选记忆的幂等整合、版本关联与冲突处理。"""
from __future__ import annotations

import json
import uuid

from .repository import MemoryRepository
from .schemas import (
    ChangeOperation,
    ConsolidationRequest,
    ConsolidationResult,
    MemoryCandidate,
    MemoryRecord,
    MemoryStatus,
    MemoryType,
    Sensitivity,
    StateTransition,
    WriteBatch,
)

# 这些槽位在同一 subject 下只能有一个当前值。likes/relationship 等可以多值共存。
_SINGLE_VALUE_PREDICATES = {
    "name", "preferred_address", "occupation", "city", "works_at",
    "scheduled_for", "advice", "questions", "style", "context",
}
_TERMINAL_VALUES = {"cancelled", "completed", "passed", "failed"}


def _memory_id(request: ConsolidationRequest, candidate: MemoryCandidate) -> str:
    """同一来源、同一候选重复提交得到同一 ID，无需依赖生产库自增主键。"""
    payload = candidate.model_dump(mode="json", exclude={"source_text_excerpt"})
    canonical = json.dumps(
        {
            "scope": request.scope.model_dump(mode="json"),
            "session": request.source.source_session_id,
            "message": request.source.source_message_id,
            "candidate": payload,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return uuid.uuid5(uuid.NAMESPACE_URL, canonical).hex


def _same_value(left: str, right: str) -> bool:
    return " ".join(left.split()).casefold() == " ".join(right.split()).casefold()


def _same_slot(record: MemoryRecord, candidate: MemoryCandidate) -> bool:
    return (
        record.memory_type == candidate.memory_type
        and record.subject == candidate.subject
        and record.predicate == candidate.predicate
    )


def _is_single_value(candidate: MemoryCandidate) -> bool:
    return candidate.predicate in _SINGLE_VALUE_PREDICATES


def _matches_for_change(
    rows: list[MemoryRecord],
    candidate: MemoryCandidate,
) -> list[MemoryRecord]:
    if candidate.target_memory_id:
        return [row for row in rows if row.memory_id == candidate.target_memory_id]

    if candidate.operation in (ChangeOperation.CANCEL, ChangeOperation.COMPLETE):
        related = []
        for row in rows:
            if row.subject != candidate.subject:
                continue
            if row.memory_type not in (MemoryType.EVENT, MemoryType.OPEN_LOOP):
                continue
            if row.predicate in ("lifecycle", "outcome") and row.value in _TERMINAL_VALUES:
                continue
            related.append(row)
        return related

    matches = [row for row in rows if _same_slot(row, candidate)]
    # 喜欢/不喜欢同一对象是当前偏好冲突，不能把两条都注入模型。
    if candidate.memory_type == MemoryType.PREFERENCE and candidate.subject == "user":
        opposite = "dislikes" if candidate.predicate == "likes" else None
        if candidate.predicate == "dislikes":
            opposite = "likes"
        if opposite:
            matches.extend(
                row for row in rows
                if row.memory_type == MemoryType.PREFERENCE
                and row.subject == "user"
                and row.predicate == opposite
                and _same_value(row.value, candidate.value)
            )
    return matches


def _new_record(
    request: ConsolidationRequest,
    candidate: MemoryCandidate,
    memory_id: str,
    supersedes_id: str | None,
) -> MemoryRecord:
    return MemoryRecord(
        memory_id=memory_id,
        user_id=request.scope.user_id,
        persona_id=request.scope.persona_id,
        memory_type=candidate.memory_type,
        subject=candidate.subject,
        predicate=candidate.predicate,
        value=candidate.value,
        summary=candidate.summary,
        source_session_id=request.source.source_session_id,
        source_message_id=request.source.source_message_id,
        source_text_excerpt=(candidate.source_text_excerpt or request.source.source_text_excerpt),
        confidence=candidate.confidence,
        importance=candidate.importance,
        created_at=request.now,
        updated_at=request.now,
        occurred_at=candidate.occurred_at,
        valid_until=candidate.valid_until,
        status=MemoryStatus.ACTIVE,
        supersedes_id=supersedes_id,
        visibility=candidate.visibility,
        sensitivity=candidate.sensitivity,
    )


def consolidate(
    repository: MemoryRepository,
    request: ConsolidationRequest,
) -> ConsolidationResult:
    """逐候选原子整合；每个新版本与其旧版本失效在同一 WriteBatch 中提交。"""
    result = ConsolidationResult()
    for candidate in request.candidates:
        if candidate.sensitivity != Sensitivity.NORMAL and not request.allow_sensitive:
            result.rejected_reasons.append("敏感候选未获显式允许，已跳过")
            continue

        memory_id = _memory_id(request, candidate)
        existing = repository.get_owned(request.scope, memory_id)
        if existing is not None:
            result.skipped_ids.append(existing.memory_id)
            continue

        owned_active = repository.list(
            request.scope, include_shared=False, include_inactive=False
        )
        # 对终态的重复描述不反复生成版本；来源重试则由上面的确定性 ID 兜底。
        identical = next(
            (
                row for row in owned_active
                if _same_slot(row, candidate) and _same_value(row.value, candidate.value)
            ),
            None,
        )
        if identical is not None:
            result.skipped_ids.append(identical.memory_id)
            continue

        matches = _matches_for_change(owned_active, candidate)
        transitions: list[StateTransition] = []
        if candidate.operation in (ChangeOperation.CANCEL, ChangeOperation.COMPLETE):
            status = (
                MemoryStatus.CANCELLED
                if candidate.operation == ChangeOperation.CANCEL
                else MemoryStatus.COMPLETED
            )
        else:
            status = MemoryStatus.CORRECTED

        for old in matches:
            # 普通多值断言不会使同槽位的其他爱好/关系失效；相反偏好仍需关闭。
            if (
                candidate.operation == ChangeOperation.ASSERT
                and not _is_single_value(candidate)
                and _same_slot(old, candidate)
            ):
                continue
            transitions.append(StateTransition(
                memory_id=old.memory_id,
                status=status,
                at=request.now,
                reason=f"{candidate.operation.value}:source_message={request.source.source_message_id}",
            ))

        if not candidate.persist:
            if transitions:
                repository.apply(WriteBatch(scope=request.scope, transitions=transitions))
                result.invalidated_ids.extend(item.memory_id for item in transitions)
            continue

        same_type_matches = [row for row in matches if row.memory_type == candidate.memory_type]
        supersedes_id = None
        if transitions and same_type_matches:
            latest = max(same_type_matches, key=lambda row: (row.created_at, row.memory_id))
            supersedes_id = latest.memory_id
        record = _new_record(request, candidate, memory_id, supersedes_id)
        written = repository.apply(WriteBatch(
            scope=request.scope,
            upserts=[record],
            transitions=transitions,
        ))
        result.invalidated_ids.extend(item.memory_id for item in transitions)
        if written:
            result.created.append(record)
        else:
            # 来源墓碑可能是在提取后、整合前写入；不能把被拦截的记录报告为已创建。
            result.skipped_ids.append(memory_id)

    result.invalidated_ids = list(dict.fromkeys(result.invalidated_ids))
    result.skipped_ids = list(dict.fromkeys(result.skipped_ids))
    return result
