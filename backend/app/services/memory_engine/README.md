# Memory Engine v2

独立的第二代角色记忆模块。只依赖 Pydantic 与 Python 标准库；独立 SQLite 测试仓储使用 `sqlite3`，不会导入或修改生产 `models.py`、`database.py`。

## 能力边界

- 六类记忆：用户事实、情景事件、偏好、关系、未完成事件、会话摘要。
- 只从 `role="user"` 的明确陈述提取；跳过第三人、引用、假设、玩笑、敏感健康/证件语境和模型回复。
- 单值事实冲突生成新版本，旧版本标为 `corrected`；取消与完成关闭原事件和待跟进记录。
- 所有读写都要求 `user_id + persona_id`；只有 `visibility=shared` 的 `user_fact` 可跨角色读取。
- 支持软失效、物理删除、按消息/会话删除完整版本链、到期不召回。
- 本地检索结合词项相关度、时效、重要性、可信度、待跟进和重复惩罚，每次最多 6 条。
- 提示词只把记忆当低权限数据，不注入来源原文，不要求每次回复提及。

本模块尚未接入聊天管线，也未提供生产数据库适配器或路由。接入边界见 `docs/architecture/memory-engine.md`。

## 快速开始

```python
from datetime import datetime, timezone
from app.services.memory_engine import (
    DialogueTurn,
    ExtractionRequest,
    MemoryEngine,
    MemoryScope,
    RetrievalRequest,
    SourceReference,
)

now = datetime(2026, 12, 21, tzinfo=timezone.utc)
engine = MemoryEngine()  # 默认进程内存仓储，重启即清空
scope = MemoryScope(user_id=1, persona_id="yui")
source = SourceReference(
    source_session_id=10,
    source_message_id=100,
    source_text_excerpt="我下周要面试",
)

# 1. 提取并整合；也可分两步调用 extract_candidates / consolidate。
result = engine.ingest(ExtractionRequest(
    scope=scope,
    source=source,
    text="我下周要面试",
    role="user",
    now=now,
))
assert len(result.consolidation.created) == 2  # 事件 + 待跟进

# 2. 改口：历史只使用用户消息，助手文本不会成为事实来源。
correction = ExtractionRequest(
    scope=scope,
    source=SourceReference(
        source_session_id=10,
        source_message_id=101,
        source_text_excerpt="刚才说错了，是周五",
    ),
    text="刚才说错了，是周五",
    history=[DialogueTurn(role="user", content="我下周要面试", message_id=100)],
    now=now,
)
candidates = engine.extract_candidates(correction)

# 3. 即使更正尚未随聊天事务提交，也先遮蔽同主题旧版本。
context = engine.build_context(RetrievalRequest(
    scope=scope,
    query_text=correction.text,
    now=now,
    superseding_subjects=list({item.subject for item in candidates}),
))
assert context.memory_ids == []
print(context.text)
```

## 六类接口

| 接口 | 输入 | 输出 | 用途 |
| --- | --- | --- | --- |
| `engine.extract_candidates` | `ExtractionRequest` | `list[MemoryCandidate]` | 只提取，不写库 |
| `engine.consolidate` | `ConsolidationRequest` | `ConsolidationResult` | 幂等写入、冲突替换、取消/完成 |
| `engine.retrieve` | `RetrievalRequest` | `RetrievalResult` | 隔离、过滤、排序、限量 |
| `engine.invalidate` | `InvalidationRequest` | `MutationResult` | 软删除/失效完整版本链 |
| `engine.delete` | `DeleteMemoryRequest` | `MutationResult` | 物理删除完整版本链并留无正文墓碑 |
| `engine.delete_by_source` | `DeleteBySourceRequest` | `MutationResult` | 按来源消息或会话删除关联版本 |
| `engine.build_context` | `RetrievalRequest` | `MemoryContext` | 检索并生成提示词上下文 |
| `engine.build_session_summary` | `SessionSummaryRequest` | `MemoryCandidate \| None` | 从用户轮次构造可替换摘要候选 |

`engine.ingest(ExtractionRequest)` 是“提取 + 整合”的便捷组合，不代表已与生产聊天事务绑定。

## 独立 SQLite

```python
from app.services.memory_engine import MemoryEngine, SQLiteMemoryRepository

repository = SQLiteMemoryRepository(":memory:")
engine = MemoryEngine(repository)
# 测试结束后
repository.close()
```

也可以传调用方明确创建的隔离测试文件路径。不要传生产数据库路径。该实现为了简单会读取测试仓储快照，且锁仅在当前实例内有效；不应直接作为高并发生产适配器。

## 测试

在 `backend/` 下执行：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q tests\test_memory_engine.py --disable-warnings --tb=short
```

同一组虚构场景分别覆盖内存和 SQLite。测试不读取真实用户聊天、不调用外部模型、不连接生产数据库。

> AI生成
