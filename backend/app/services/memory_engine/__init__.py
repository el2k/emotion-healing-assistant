# -*- coding: utf-8 -*-
"""独立第二代角色记忆引擎。

Codex 可只依赖 MemoryEngine 门面；各子组件也可分别替换和测试。
"""
from __future__ import annotations

from .consolidation import consolidate
from .extractor import build_session_summary_candidate, extract_candidates
from .prompt_builder import build_context as render_context
from .repository import InMemoryMemoryRepository, MemoryRepository, SQLiteMemoryRepository
from .retriever import LocalLexicalScorer, MemoryRetriever, SemanticScorer
from .schemas import (
    ChangeOperation,
    ConsolidationRequest,
    ConsolidationResult,
    DeleteBySourceRequest,
    DeleteMemoryRequest,
    DialogueTurn,
    ExtractionRequest,
    IngestionResult,
    InvalidationRequest,
    MemoryCandidate,
    MemoryContext,
    MemoryRecord,
    MemoryScope,
    MemoryStatus,
    MemoryType,
    MutationResult,
    RetrievalRequest,
    RetrievalResult,
    ScoredMemory,
    Sensitivity,
    SessionSummaryRequest,
    SourceReference,
    Visibility,
)


class MemoryEngine:
    """同步、可独立运行的应用服务；不持有生产数据库或全局配置。"""

    def __init__(
        self,
        repository: MemoryRepository | None = None,
        semantic_scorer: SemanticScorer | None = None,
    ) -> None:
        self.repository = repository or InMemoryMemoryRepository()
        self.retriever = MemoryRetriever(self.repository, semantic_scorer)

    def extract_candidates(self, request: ExtractionRequest) -> list[MemoryCandidate]:
        return extract_candidates(request)

    def consolidate(self, request: ConsolidationRequest) -> ConsolidationResult:
        return consolidate(self.repository, request)

    def ingest(self, request: ExtractionRequest) -> IngestionResult:
        """便于离线适配器使用的提取+整合组合；生产事务边界由 Codex 决定。"""
        candidates = self.extract_candidates(request)
        consolidated = self.consolidate(ConsolidationRequest(
            scope=request.scope,
            source=request.source,
            candidates=candidates,
            now=request.now,
        ))
        return IngestionResult(candidates=candidates, consolidation=consolidated)

    def retrieve(self, request: RetrievalRequest) -> RetrievalResult:
        return self.retriever.retrieve(request)

    def invalidate(self, request: InvalidationRequest) -> MutationResult:
        return self.repository.invalidate(request)

    def delete(self, request: DeleteMemoryRequest) -> MutationResult:
        return self.repository.delete(
            request.scope, request.memory_id, request.cascade_versions
        )

    def delete_by_source(self, request: DeleteBySourceRequest) -> MutationResult:
        return self.repository.delete_by_source(request)

    def build_context(self, request: RetrievalRequest, max_chars: int = 1600) -> MemoryContext:
        return render_context(self.retrieve(request), max_chars=max_chars)

    def build_session_summary(
        self, request: SessionSummaryRequest
    ) -> MemoryCandidate | None:
        return build_session_summary_candidate(request)


__all__ = [
    "ChangeOperation",
    "ConsolidationRequest",
    "ConsolidationResult",
    "DeleteBySourceRequest",
    "DeleteMemoryRequest",
    "DialogueTurn",
    "ExtractionRequest",
    "InMemoryMemoryRepository",
    "IngestionResult",
    "InvalidationRequest",
    "LocalLexicalScorer",
    "MemoryCandidate",
    "MemoryContext",
    "MemoryEngine",
    "MemoryRecord",
    "MemoryRepository",
    "MemoryRetriever",
    "MemoryScope",
    "MemoryStatus",
    "MemoryType",
    "MutationResult",
    "RetrievalRequest",
    "RetrievalResult",
    "SQLiteMemoryRepository",
    "ScoredMemory",
    "SemanticScorer",
    "Sensitivity",
    "SessionSummaryRequest",
    "SourceReference",
    "Visibility",
    "build_session_summary_candidate",
    "consolidate",
    "extract_candidates",
    "render_context",
]
