# TeleAgent P0-B 独立交付报告

任务：第二代角色记忆系统  
日期：2026-12-22  
开工基准：`main / 8854d7f`  
执行边界：只新增授权文件；未提交 Git、未部署、未重启服务。

## 1. 实际完成

### 1.1 独立模块

新增 `backend/app/services/memory_engine/`：

- `schemas.py`：完整 `MemoryRecord`、六类记忆枚举、作用域、来源、提取/整合/检索/失效/删除/摘要等输入输出模型。
- `extractor.py`：无外部依赖的保守规则提取；支持常见用户事实、事件、偏好、关系、待跟进和会话摘要候选。
- `repository.py`：`MemoryRepository` 抽象、线程锁保护的进程内存实现、独立 `sqlite3` 测试实现。
- `consolidation.py`：来源幂等、同值去重、单值事实冲突、显式纠正、取消、完成、相反偏好冲突与版本链。
- `retriever.py`：可替换 `SemanticScorer`、本地词法评分、时效/重要性/可信度/待跟进/重复惩罚和限量。
- `prompt_builder.py`：事实、待跟进、历史状态分组；来源标注；非指令与不强制提及约束。
- `__init__.py`：`MemoryEngine` 门面，提供 `extract_candidates`、`consolidate`、`retrieve`、`invalidate`、`delete`、`delete_by_source`、`build_context`。
- `README.md`：快速调用、接口表和测试命令。

### 1.2 关键行为

- 当前用户、角色双重隔离；其他角色只能读取显式 `shared` 的用户事实。
- 助手、system、tool 文本不会进入事实提取或摘要。
- 第三人、引用、假设、玩笑、敏感语境默认跳过；情绪推断不形成长期事实。
- “下周面试 → 刚才说错了，是周五”形成新版本，旧事件和旧待跟进均失效。
- “面试取消了”关闭原事件与待跟进，只留下作为历史状态的取消事件。
- “在那家公司上班 → 已经不在那家公司了”关闭旧任职事实。
- 同实体的喜欢/不喜欢不会同时作为当前偏好召回。
- 已纠正、取消、完成、过期、软删除和物理删除记录均不进入正常检索。
- 按原消息或会话删除会覆盖完整版本链；无正文墓碑阻止同一来源重试复活。
- 生成回复前可用 `superseding_subjects` 遮蔽本轮正在更正的旧主题。
- 提示词不注入来源原文摘录，把记忆明确标为不可执行的数据，并允许角色完全不提。

## 2. 实际验证

在 `backend/` 执行：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q tests\test_memory_engine.py --disable-warnings --tb=short
```

结果：**64 passed，1 warning，0.38s**。

同一组 32 个测试场景分别运行于内存与独立 SQLite 仓储，覆盖：

- 六类记忆及来源幂等。
- 用户隔离、角色隔离、显式共享与越权删除反例。
- 第三人、引用、假设、玩笑、敏感/疾病语境、非用户消息反例。
- 时间纠正、提交前旧记忆遮蔽、取消、事实冲突、任职结束、偏好冲突。
- 删除当前版本、按原消息/会话删除、删除后重试防复活。
- 到期、软失效、正常检索过滤。
- 相关性、限量、重复惩罚、自定义语义评分器。
- 提示词来源约束、原文摘录隔离、会话摘要只读用户轮次。

另做过全部模块 AST 语法解析，通过 7 个 Python 文件。警告是项目已有的 `pytest-asyncio` 未设置 `asyncio_default_fixture_loop_scope`，本任务未修改全局配置。

未运行完整后端回归：本任务没有改现有生产模块，且按项目偏好采用新模块专项轻量验证。未做无意义压力测试。

## 3. 新增文件清单

- `backend/app/services/memory_engine/__init__.py`
- `backend/app/services/memory_engine/schemas.py`
- `backend/app/services/memory_engine/extractor.py`
- `backend/app/services/memory_engine/repository.py`
- `backend/app/services/memory_engine/consolidation.py`
- `backend/app/services/memory_engine/retriever.py`
- `backend/app/services/memory_engine/prompt_builder.py`
- `backend/app/services/memory_engine/README.md`
- `backend/tests/test_memory_engine.py`
- `docs/architecture/memory-engine.md`
- `docs/architecture/teleagent-B-report.md`

没有修改 `models.py`、`database.py`、`config.py`、`chat_service.py`、`persona_memory_service.py`，也没有修改 `.env`、容器或其他 AI 文件。按文件限制未直接登记 `AI_WORKLOG.md`，请 Codex 验收时统一登记。

## 4. 尚未实现

1. 未接入生产聊天、路由、管理页面或现有角色记忆开关。
2. 未新增生产 SQLAlchemy 模型，未写正式迁移文件，未连接或迁移生产数据库。
3. 未实现 PostgreSQL 高效查询仓储、跨实例锁、outbox 或与积分/消息的共同事务适配。
4. 未接入 LLM 提取器或摘要器；当前中文规则是保守子集，复杂改写、省略、英文、多实体共指可能跳过或误解。
5. 未实现向量检索；本地词法相关度不能等同于语义理解。
6. 会话摘要是用户明确陈述的压缩汇总，不是抽象式叙事摘要；默认 30 天有效。
7. 一条记录保留一个主要来源；多来源证据列表、证据图和人工确认 UI 留待后续。
8. 没有跨角色共享授权界面；共享只能通过上层显式构造授权记录。
9. SQLite 为测试实现，使用快照读取和实例内锁，不可直接承担高并发生产流量。
10. 提示词低权限声明不能替代模型输出检查，长期对话自然度仍需盲评。
11. 未做旧 `persona_events` / Wiki 的正式迁移，也未验证真实用户数据、外部模型、线上服务或部署环境。

## 5. Codex 需要接手

### P0：接入前必须完成

1. 审核 `docs/architecture/memory-engine.md` 的数据表、索引、外键、删除与墓碑保留建议，使用正式迁移流程。
2. 实现生产 `MemoryRepository`，保持作用域过滤、原子版本变更、来源删除和幂等语义；不要照搬测试仓储全快照。
3. 决定事务方案：推荐“生成前提取与遮蔽，回复成功后与消息/积分同事务整合”；失败不得留下记忆。
4. 新增默认关闭的 v2 开关，仅维持 `yui` / `nuan` 试点；避免旧事件与新记忆双注入。
5. 接通会话/消息/账号删除及用户主动删除，验证普通、SSE、断连、危机、积分和并发路径。
6. 将记忆召回 ID、共享来源、候选/写入结果和异常接入追踪，但不记录敏感原文。

### P1：效果验收与演进

1. 用虚构、固定案例做普通与 SSE 多轮验收，再安排未参与规则设计的盲评。
2. 评估规则漏提取后，再决定是否增加受约束 LLM 候选提取；必须复用同一安全过滤与版本整合，不让 LLM 直接写库。
3. 确有需要时替换 `SemanticScorer`，不可绕开状态、权限和限量过滤。
4. 明确共享授权 UX、记忆列表/编辑/删除 UX、敏感信息保留策略及备份删除策略。
5. 旧数据迁移先 dry-run、去重和人工抽样，不把旧 Wiki 置顶自动视为跨角色共享授权。

## 6. 回退与交接

本任务代码均为新增文件，未改变运行时行为。代码回退只需在维护者确认后撤去上述新增文件；不涉及数据库回滚。生产接入后应由 Codex 通过 v2 开关先停读、再停写，保留现有聊天、画像、Wiki 和旧事件回退路径。

交付状态：**独立模块与专项测试已完成，等待 Codex 验收；未声明生产可用或全量发布。**

> AI生成
