# -*- coding: utf-8 -*-
"""仓储抽象与两种完全隔离的本地测试实现。

不会导入 app.database / app.models，也不会注册 SQLAlchemy 生产模型。SQLite 实现
只打开调用方显式给出的独立路径，适合单元测试与本地集成验证，不是生产迁移。
"""
from __future__ import annotations

import sqlite3
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .schemas import (
    DeleteBySourceRequest,
    InvalidationRequest,
    MemoryRecord,
    MemoryScope,
    MemoryStatus,
    MemoryType,
    MutationResult,
    RetrievalRequest,
    StateTransition,
    Visibility,
    WriteBatch,
    as_utc,
)

_SourceKey = tuple[int, str, int, int]


@dataclass
class _RepositoryState:
    records: dict[str, MemoryRecord] = field(default_factory=dict)
    tombstones: set[str] = field(default_factory=set)
    deleted_sources: set[_SourceKey] = field(default_factory=set)


class MemoryRepository(ABC):
    """所有公开读取/变更都以 MemoryScope 为强制边界。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()

    @abstractmethod
    def _load_state(self) -> _RepositoryState:
        raise NotImplementedError

    @abstractmethod
    def _save_changes(
        self,
        upserts: list[MemoryRecord],
        delete_ids: set[str] | None = None,
        new_tombstones: set[str] | None = None,
        new_deleted_sources: set[_SourceKey] | None = None,
    ) -> None:
        """单次原子提交；生产适配器应保持同样语义。"""
        raise NotImplementedError

    @staticmethod
    def _source_key(record: MemoryRecord) -> _SourceKey:
        return (
            record.user_id,
            record.persona_id,
            record.source_session_id,
            record.source_message_id,
        )

    @staticmethod
    def _is_owned(record: MemoryRecord, scope: MemoryScope) -> bool:
        return record.user_id == scope.user_id and record.persona_id == scope.persona_id

    @staticmethod
    def _is_visible(record: MemoryRecord, scope: MemoryScope, include_shared: bool) -> bool:
        if record.user_id != scope.user_id:
            return False
        if record.persona_id == scope.persona_id:
            return True
        return bool(
            include_shared
            and record.visibility == Visibility.SHARED
            and record.memory_type == MemoryType.USER_FACT
        )

    @staticmethod
    def _copy(record: MemoryRecord) -> MemoryRecord:
        return record.model_copy(deep=True)

    def create(self, record: MemoryRecord) -> bool:
        """便捷写入；被删除的同一来源/ID 不会因重试复活。"""
        batch = WriteBatch(scope=record.scope, upserts=[record])
        return bool(self.apply(batch))

    def get_owned(self, scope: MemoryScope, memory_id: str) -> MemoryRecord | None:
        with self._lock:
            record = self._load_state().records.get(memory_id)
            return self._copy(record) if record and self._is_owned(record, scope) else None

    def list(
        self,
        scope: MemoryScope,
        *,
        include_shared: bool = False,
        include_inactive: bool = False,
    ) -> list[MemoryRecord]:
        with self._lock:
            rows = [
                self._copy(record)
                for record in self._load_state().records.values()
                if self._is_visible(record, scope, include_shared)
                and (include_inactive or record.status == MemoryStatus.ACTIVE)
            ]
        return rows

    def apply(self, batch: WriteBatch) -> list[str]:
        """原子应用新增版本和旧版本状态变化，返回实际写入的 upsert ID。"""
        with self._lock:
            state = self._load_state()
            changed: dict[str, MemoryRecord] = {}
            transition_map = {item.memory_id: item for item in batch.transitions}

            for transition in transition_map.values():
                old = state.records.get(transition.memory_id)
                if old is None or not self._is_owned(old, batch.scope):
                    raise ValueError("不能变更其他用户/角色或不存在的记忆")
                if transition.memory_id in state.tombstones:
                    continue
                updated = old.model_copy(deep=True)
                updated.status = transition.status
                updated.updated_at = transition.at
                updated.invalidation_reason = transition.reason
                changed[updated.memory_id] = updated

            written: list[str] = []
            for record in batch.upserts:
                if not self._is_owned(record, batch.scope):
                    raise ValueError("写入记录与批次作用域不一致")
                if record.supersedes_id:
                    previous = state.records.get(record.supersedes_id) or changed.get(record.supersedes_id)
                    if previous is None or not self._is_owned(previous, batch.scope):
                        raise ValueError("supersedes_id 必须指向同一用户、同一角色的已有版本")
                source_key = self._source_key(record)
                existing = state.records.get(record.memory_id)
                if (
                    record.memory_id in state.tombstones
                    or source_key in state.deleted_sources
                    or (existing and existing.status == MemoryStatus.DELETED
                        and record.status == MemoryStatus.ACTIVE)
                ):
                    continue
                changed[record.memory_id] = self._copy(record)
                written.append(record.memory_id)

            if changed:
                self._save_changes(list(changed.values()))
            return written

    def mark_accessed(self, scope: MemoryScope, memory_ids: list[str], at: datetime) -> None:
        at = as_utc(at)
        wanted = set(memory_ids)
        with self._lock:
            state = self._load_state()
            changed = []
            for memory_id in wanted:
                record = state.records.get(memory_id)
                if (
                    record is None
                    or record.status != MemoryStatus.ACTIVE
                    or not self._is_visible(record, scope, include_shared=True)
                ):
                    continue
                updated = record.model_copy(deep=True)
                updated.last_accessed_at = at
                updated.access_count += 1
                changed.append(updated)
            if changed:
                self._save_changes(changed)

    def expire(self, scope: MemoryScope, now: datetime) -> list[str]:
        """惰性过期当前角色自己的记录；共享记录即使过期也不会被检索。"""
        now = as_utc(now)
        with self._lock:
            state = self._load_state()
            changed = []
            for record in state.records.values():
                if (
                    self._is_owned(record, scope)
                    and record.status == MemoryStatus.ACTIVE
                    and record.valid_until is not None
                    and record.valid_until <= now
                ):
                    updated = record.model_copy(deep=True)
                    updated.status = MemoryStatus.EXPIRED
                    updated.updated_at = now
                    updated.invalidation_reason = "valid_until 已到"
                    changed.append(updated)
            if changed:
                self._save_changes(changed)
            return [record.memory_id for record in changed]

    @staticmethod
    def _with_versions(
        state: _RepositoryState,
        scope: MemoryScope,
        initial_ids: set[str],
        cascade: bool,
    ) -> set[str]:
        """扩展到同一作用域内的完整前驱/后继版本链。"""
        result = set(initial_ids)
        if not cascade:
            return result
        changed = True
        while changed:
            changed = False
            for record in state.records.values():
                if not MemoryRepository._is_owned(record, scope):
                    continue
                if record.memory_id in result and record.supersedes_id:
                    previous = state.records.get(record.supersedes_id)
                    if previous and previous.memory_id not in result and MemoryRepository._is_owned(previous, scope):
                        result.add(previous.memory_id)
                        changed = True
                if record.memory_id not in result and record.supersedes_id in result:
                    result.add(record.memory_id)
                    changed = True
        return result

    def invalidate(self, request: InvalidationRequest) -> MutationResult:
        """软失效；只能操作当前角色自己拥有的记录，不能借共享事实越权。"""
        with self._lock:
            state = self._load_state()
            target = state.records.get(request.memory_id)
            if target is None or not self._is_owned(target, request.scope):
                return MutationResult()
            ids = self._with_versions(
                state, request.scope, {request.memory_id}, request.cascade_versions
            )
            changed = []
            for memory_id in ids:
                record = state.records[memory_id]
                updated = record.model_copy(deep=True)
                updated.status = request.status
                updated.updated_at = request.now
                updated.invalidation_reason = request.reason
                changed.append(updated)
            if changed:
                self._save_changes(changed)
            return MutationResult(affected_ids=sorted(ids))

    def delete(self, scope: MemoryScope, memory_id: str, cascade_versions: bool = True) -> MutationResult:
        """物理删除并留下不含正文的墓碑，防止同一消息重试时复活。"""
        with self._lock:
            state = self._load_state()
            target = state.records.get(memory_id)
            if target is None or not self._is_owned(target, scope):
                return MutationResult()
            ids = self._with_versions(state, scope, {memory_id}, cascade_versions)
            sources = {self._source_key(state.records[item]) for item in ids}
            self._save_changes([], set(ids), set(ids), sources)
            return MutationResult(affected_ids=sorted(ids))

    def delete_by_source(self, request: DeleteBySourceRequest) -> MutationResult:
        """删除指定来源及其全部后继版本，避免只删旧版本后留下修订副本。"""
        with self._lock:
            state = self._load_state()
            initial = {
                record.memory_id
                for record in state.records.values()
                if self._is_owned(record, request.scope)
                and (request.source_session_id is None
                     or record.source_session_id == request.source_session_id)
                and (request.source_message_id is None
                     or record.source_message_id == request.source_message_id)
            }
            if not initial:
                return MutationResult()
            ids = self._with_versions(state, request.scope, initial, cascade=True)
            sources = {self._source_key(state.records[item]) for item in ids}
            self._save_changes([], set(ids), set(ids), sources)
            return MutationResult(affected_ids=sorted(ids))


class InMemoryMemoryRepository(MemoryRepository):
    """线程锁保护的进程内存实现；数据随进程结束消失。"""

    def __init__(self) -> None:
        super().__init__()
        self._state = _RepositoryState()

    def _load_state(self) -> _RepositoryState:
        return _RepositoryState(
            records={key: self._copy(value) for key, value in self._state.records.items()},
            tombstones=set(self._state.tombstones),
            deleted_sources=set(self._state.deleted_sources),
        )

    def _save_changes(
        self,
        upserts: list[MemoryRecord],
        delete_ids: set[str] | None = None,
        new_tombstones: set[str] | None = None,
        new_deleted_sources: set[_SourceKey] | None = None,
    ) -> None:
        for record in upserts:
            self._state.records[record.memory_id] = self._copy(record)
        for memory_id in delete_ids or set():
            self._state.records.pop(memory_id, None)
        self._state.tombstones.update(new_tombstones or set())
        self._state.deleted_sources.update(new_deleted_sources or set())


class SQLiteMemoryRepository(MemoryRepository):
    """独立 sqlite3 测试仓储；JSON 保存完整记录，索引列只用于隔离与来源查询。"""

    def __init__(self, path: str | Path = ":memory:") -> None:
        super().__init__()
        self._connection = sqlite3.connect(str(path), check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        with self._connection:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS memory_engine_records_v2 (
                    memory_id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    persona_id TEXT NOT NULL,
                    memory_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    visibility TEXT NOT NULL,
                    source_session_id INTEGER NOT NULL,
                    source_message_id INTEGER NOT NULL,
                    supersedes_id TEXT,
                    valid_until TEXT,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_memory_engine_v2_scope
                    ON memory_engine_records_v2(user_id, persona_id, status);
                CREATE INDEX IF NOT EXISTS ix_memory_engine_v2_source
                    ON memory_engine_records_v2(user_id, persona_id,
                        source_session_id, source_message_id);
                CREATE TABLE IF NOT EXISTS memory_engine_tombstones_v2 (
                    memory_id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    persona_id TEXT NOT NULL,
                    source_session_id INTEGER NOT NULL,
                    source_message_id INTEGER NOT NULL
                );
                """
            )

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def _load_state(self) -> _RepositoryState:
        rows = self._connection.execute(
            "SELECT payload FROM memory_engine_records_v2"
        ).fetchall()
        records = {
            record.memory_id: record
            for row in rows
            for record in [MemoryRecord.model_validate_json(row["payload"])]
        }
        tombstone_rows = self._connection.execute(
            "SELECT memory_id, user_id, persona_id, source_session_id, source_message_id "
            "FROM memory_engine_tombstones_v2"
        ).fetchall()
        return _RepositoryState(
            records=records,
            tombstones={row["memory_id"] for row in tombstone_rows},
            deleted_sources={
                (row["user_id"], row["persona_id"], row["source_session_id"],
                 row["source_message_id"])
                for row in tombstone_rows
            },
        )

    @staticmethod
    def _record_params(record: MemoryRecord) -> tuple:
        return (
            record.memory_id,
            record.user_id,
            record.persona_id,
            record.memory_type.value,
            record.status.value,
            record.visibility.value,
            record.source_session_id,
            record.source_message_id,
            record.supersedes_id,
            record.valid_until.isoformat() if record.valid_until else None,
            record.model_dump_json(),
        )

    def _save_changes(
        self,
        upserts: list[MemoryRecord],
        delete_ids: set[str] | None = None,
        new_tombstones: set[str] | None = None,
        new_deleted_sources: set[_SourceKey] | None = None,
    ) -> None:
        delete_ids = delete_ids or set()
        new_tombstones = new_tombstones or set()
        del new_deleted_sources  # SQLite 从删除前原行取得墓碑来源，不从集合猜测映射。
        with self._connection:
            tombstone_rows = []
            for memory_id in new_tombstones:
                old = self._connection.execute(
                    "SELECT user_id, persona_id, source_session_id, source_message_id "
                    "FROM memory_engine_records_v2 WHERE memory_id = ?", (memory_id,)
                ).fetchone()
                if old is not None:
                    tombstone_rows.append((
                        memory_id, old["user_id"], old["persona_id"],
                        old["source_session_id"], old["source_message_id"],
                    ))
            self._connection.executemany(
                """
                INSERT INTO memory_engine_records_v2 (
                    memory_id, user_id, persona_id, memory_type, status, visibility,
                    source_session_id, source_message_id, supersedes_id, valid_until, payload
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(memory_id) DO UPDATE SET
                    user_id=excluded.user_id, persona_id=excluded.persona_id,
                    memory_type=excluded.memory_type, status=excluded.status,
                    visibility=excluded.visibility,
                    source_session_id=excluded.source_session_id,
                    source_message_id=excluded.source_message_id,
                    supersedes_id=excluded.supersedes_id,
                    valid_until=excluded.valid_until, payload=excluded.payload
                """,
                [self._record_params(record) for record in upserts],
            )
            for memory_id in delete_ids:
                self._connection.execute(
                    "DELETE FROM memory_engine_records_v2 WHERE memory_id = ?", (memory_id,)
                )
            self._connection.executemany(
                "INSERT OR REPLACE INTO memory_engine_tombstones_v2 "
                "(memory_id, user_id, persona_id, source_session_id, source_message_id) "
                "VALUES (?, ?, ?, ?, ?)",
                tombstone_rows,
            )
