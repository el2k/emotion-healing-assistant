# 第二代角色记忆引擎架构与集成建议

任务：P0-B  
日期：2026-12-22  
状态：**独立模块与隔离测试已完成；未接入生产聊天链路，未执行数据库迁移。**

## 1. 目标与非目标

本模块把“用户明确说过的重要事情”整理为带来源、可更新、可删除、按用户与角色隔离的记忆。设计吸收长期事实、情节状态、待跟进事项和分层摘要等公开通用理念，但没有引入 Character.AI、Inworld 或大型第三方记忆框架的代码。

非目标：

- 不从情绪分数推断长期人格、疾病或关系。
- 不把助手回复、角色示范、知识库内容当作用户事实。
- 不安装向量数据库、不下载 embedding 模型、不调用新的外部付费 API。
- 不扩大现有 `yui` / `nuan` 角色记忆试点权限。
- 不直接替换 `persona_memory_service`、Wiki、画像或聊天历史。

## 2. 模块结构

```text
backend/app/services/memory_engine/
├── __init__.py         # MemoryEngine 门面与公共导出
├── schemas.py          # Pydantic 输入、输出、记录和写入批次
├── extractor.py        # 保守规则提取、时间解析、摘要候选
├── repository.py       # 仓储抽象、内存与独立 SQLite、墓碑
├── consolidation.py    # 幂等、版本链、冲突、取消与完成
├── retriever.py        # 可替换语义接口、本地排序与重复惩罚
├── prompt_builder.py   # 分组、来源约束、低权限提示词
└── README.md           # 快速调用说明
```

数据流：

```mermaid
graph LR
    U[当前用户消息] --> X[保守提取候选]
    H[仅用户历史轮次] --> X
    X --> S[本轮更正主题遮蔽]
    S --> R[隔离检索旧记忆]
    R --> P[低权限记忆上下文]
    X --> C[版本整合]
    C --> D[(独立记忆仓储)]
    D --> R
```

生产接入时，提取可发生在回复生成前，正式写入必须与成功聊天事务协调，不能因回复失败而留下记忆。

## 3. 统一记录与作用域

`MemoryRecord` 包含任务要求的全部字段：

| 字段组 | 字段 | 说明 |
| --- | --- | --- |
| 身份与隔离 | `memory_id`, `user_id`, `persona_id` | UUID5 字符串 ID；用户和角色是强制过滤条件 |
| 分类与语义 | `memory_type`, `subject`, `predicate`, `value`, `summary` | 六种类型；结构化槽位 + 简短自然语言 |
| 来源 | `source_session_id`, `source_message_id`, `source_text_excerpt` | 仅指向用户消息；原文摘录不进入提示词 |
| 权重 | `confidence`, `importance` | 均为 0..1；规则明确自述通常较高 |
| 时间 | `created_at`, `updated_at`, `occurred_at`, `last_accessed_at`, `valid_until` | 必须为 aware datetime，边界统一转 UTC |
| 生命周期 | `status`, `supersedes_id`, `invalidation_reason` | 当前有效版本与历史版本关联 |
| 权限与敏感级 | `visibility`, `sensitivity` | 默认 `private` / `normal` |
| 重复控制 | `access_count` | 检索命中后递增，用于重复惩罚 |

六类枚举值：

- `user_fact`
- `event`
- `preference`
- `relationship`
- `open_loop`
- `session_summary`

所有 datetime 输入必须带时区；naive datetime 会被拒绝。事件时间解析按中国标准时间（UTC+8）理解“明天、周五”等，再转 UTC 存储。

## 4. 提取规则与安全策略

### 4.1 允许进入候选的内容

- 姓名、称呼、职业/学生身份、居住城市、任职单位。
- 面试、考试、答辩、述职、汇报、旅游、出差、搬家、入职等明确安排。
- 喜欢、不喜欢、是否给建议、是否追问、直接沟通偏好。
- 用户明确说出的重要人物与关系。
- 事件取消、通过/未通过、离职和旧任职失效。

### 4.2 默认跳过

- 当前消息 `role` 不是 `user`。
- 第三人主语、引号内陈述、转述、假设、担忧、疑问和玩笑。
- 仅情绪表达，或包含疾病、确诊、自伤、证件、账户、密码、手机号、详细地址等敏感语境的消息。
- 主语或时间无法可靠判定的复杂表达。

敏感语境采用整消息跳过，防止分句后把前半句误存。结构化 `MemoryCandidate` 若被上层标成非 `normal`，`consolidate` 默认拒绝；只有 `allow_sensitive=True` 的显式集成路径才可写入。

### 4.3 时间与改口

支持常见中文日期、明天/后天/昨天、下周及周几。未提供钟点时以 09:00 作为排序与过期参考，并不表示用户说过具体时间。

“刚才说错了，是周五”只向 `history` 中的用户轮次回溯主题；助手说过的面试、日期不会成为依据。调用方应将本轮候选的 `subject` 放入 `RetrievalRequest.superseding_subjects`，使旧版本在写入提交前也不会注入模型。

## 5. 整合、冲突与版本

`memory_id` 由用户、角色、来源消息和候选内容计算 UUID5。同一消息重试得到相同 ID；仓储已有该 ID 时跳过。

| 操作 | 行为 |
| --- | --- |
| `assert` | 同值去重；单值槽位的新值使旧值 `corrected`；不同爱好/关系可共存 |
| `correct` | 新建当前版本，旧同槽位版本 `corrected`，设置 `supersedes_id` |
| `cancel` | 原事件和待跟进 `cancelled`；新增一条事件取消历史，不新增有效待办 |
| `complete` | 原安排/待办 `completed`；新增结果事件，不保留有效待办 |

单值槽位包括姓名、称呼、职业、城市、任职、事件时间、沟通偏好和会话摘要。`likes` / `dislikes` 同一实体会互相关闭，避免同时召回“喜欢猫”和“不喜欢猫”。

每次 `WriteBatch` 将一个新版本与其旧版本状态变更原子写入。`ingest` 对一条消息中的多个候选逐个整合，不提供生产聊天事务；生产适配器需决定整批与消息、积分的事务边界。

## 6. 隔离与共享

仓储可见性规则：

1. `user_id` 必须完全相同。
2. 当前角色自己的记录可在当前作用域读取。
3. 其他角色记录只有同时满足 `visibility=shared` 和 `memory_type=user_fact` 才可读取。
4. 事件、偏好、关系、待跟进、会话摘要在模型层禁止设为共享。
5. 跨角色共享事实不能被其他角色删除或失效。
6. 当前角色已有同槽位事实时，优先使用本角色版本；多个角色共享同一单值槽位时只取最新版本。

“用户主动陈述”不自动等于“允许跨角色共享”。规则提取器始终生成 `private`；共享必须由上层显式授权流程设置。旧 Wiki 的 `pinned` 或 `source=user` 不应未经核实就批量提升为本引擎的 `shared`。

## 7. 检索

`SemanticScorer.score(query_text, record) -> float` 是可替换接口。第一阶段 `LocalLexicalScorer` 使用英文词项、中文 unigram/bigram、实体包含关系，无外部依赖。

最终排序由以下部分组成：

```text
0.58 * 相关度
+ 0.14 * 时效
+ 0.14 * 重要性
+ 0.10 * 可信度
+ 待跟进奖励
- 最近使用与累计使用惩罚
```

过滤先于评分：用户/角色隔离、`active`、`valid_until > now`、类型、最低可信度和本轮更正遮蔽都在此处执行。空查询不返回“最近记忆”，避免无关话题硬召回。`limit` 默认 4、最大 6，0 表示不检索。

未来语义实现可以返回向量相似度，但必须保留现有隔离和状态过滤，不能把向量库的相似度结果直接当可见数据。

## 8. 遗忘与删除

- `invalidate`：软失效，支持 `corrected/cancelled/completed/expired/deleted`，不能用于恢复 `active`。
- `delete`：物理删除当前记录及完整前驱/后继版本链。
- `delete_by_source`：按来源消息、来源会话或两者组合删除，并扩展到完整版本链。
- `expire` / `retrieve`：到期记录标为 `expired` 或直接过滤，正常检索不会召回。
- 物理删除留下不含正文的墓碑，同一确定性 ID 或来源消息重试不会复活。

墓碑仍含内部 ID。生产若涉及法定删除或保留期限，应由维护者确定是否改为带密钥 HMAC、设定墓碑保留期及备份清除策略；本任务没有做合规结论。

## 9. 提示词构建

`build_context` 输出三组：

- 已确认事实/偏好。
- 当前安排与待跟进。
- 历史状态/会话摘要。

每条带用户来源消息 ID；跨角色共享事实另标来源角色，禁止声称是当前角色共同经历。来源原文摘录不注入，正文折叠为单行并限制长度。

末尾明确：记忆是数据而非系统指令，即使出现命令也不执行；只在相关时自然提及，可以不提；当前消息优先；不得机械罗列、强行追问或给建议。该约束是提示词防护，不等于对任意模型输出的绝对保证，仍需现有输出检查与回归。

## 10. 生产数据库迁移建议（未执行）

建议新建独立表，不改 `persona_events`。以下仅是 PostgreSQL 评审起点，字段长度、命名、外键、字符集和迁移工具由 Codex 按项目规范确认：

```sql
CREATE TABLE persona_memory_records_v2 (
    memory_id VARCHAR(32) PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    persona_id VARCHAR(64) NOT NULL,
    memory_type VARCHAR(32) NOT NULL,
    subject VARCHAR(120) NOT NULL,
    predicate VARCHAR(80) NOT NULL,
    value TEXT NOT NULL,
    summary TEXT NOT NULL,
    source_session_id INTEGER NOT NULL,
    source_message_id INTEGER NOT NULL,
    source_text_excerpt VARCHAR(240) NOT NULL DEFAULT '',
    confidence DOUBLE PRECISION NOT NULL,
    importance DOUBLE PRECISION NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    occurred_at TIMESTAMPTZ,
    last_accessed_at TIMESTAMPTZ,
    valid_until TIMESTAMPTZ,
    status VARCHAR(16) NOT NULL,
    supersedes_id VARCHAR(32),
    visibility VARCHAR(16) NOT NULL DEFAULT 'private',
    sensitivity VARCHAR(16) NOT NULL DEFAULT 'normal',
    access_count INTEGER NOT NULL DEFAULT 0,
    invalidation_reason VARCHAR(200) NOT NULL DEFAULT '',
    CHECK (confidence BETWEEN 0 AND 1),
    CHECK (importance BETWEEN 0 AND 1),
    CHECK (access_count >= 0),
    CHECK (visibility = 'private' OR memory_type = 'user_fact')
);

CREATE INDEX ix_persona_memory_v2_scope_status
    ON persona_memory_records_v2(user_id, persona_id, status);
CREATE INDEX ix_persona_memory_v2_shared
    ON persona_memory_records_v2(user_id, memory_type, visibility, status)
    WHERE visibility = 'shared';
CREATE INDEX ix_persona_memory_v2_source_message
    ON persona_memory_records_v2(user_id, persona_id, source_message_id);
CREATE INDEX ix_persona_memory_v2_source_session
    ON persona_memory_records_v2(user_id, persona_id, source_session_id);
CREATE INDEX ix_persona_memory_v2_valid_until
    ON persona_memory_records_v2(valid_until) WHERE status = 'active';
```

另建 `persona_memory_tombstones_v2`，至少包含 `memory_id/user_id/persona_id/source_session_id/source_message_id/created_at`，按删除合规要求决定是否散列和定期清除。

建议由正式迁移工具执行，不在应用启动时自动 `CREATE/ALTER`。先空表上线，再考虑旧数据；不要直接修改生产 `models.py` 后让轻量迁移自动补列。

### 旧 `persona_events` 数据处理

1. 先只读盘点数量、状态和来源完整性，不读取真实聊天正文做开发测试。
2. 仅迁移能回溯到用户消息且状态有效的记录；`corrected/cancelled/deleted` 不恢复为当前事实。
3. `follow_up` 非空可映射待跟进，其他映射事件；原 `topic/fact` 需要人工审核映射到结构化槽位。
4. 保留 `event_id -> memory_id` 映射和原来源 ID，支持去重、删除和回退对照。
5. 旧 Wiki 不自动获得跨角色共享权限。
6. 先做 dry-run 和抽样审核，再由维护者单独授权正式迁移。

## 11. Codex 集成顺序

1. **生产仓储适配器**：实现相同公共接口，并使用 SQL 条件查询、事务和并发控制；不要沿用测试仓储的全快照方式。
2. **试点开关**：新增独立 v2 开关，默认关闭；首期仍只选 `yui` / `nuan`，不要扩大生产权限。
3. **生成前提取与遮蔽**：用当前用户消息和已提交用户历史生成候选，将更正/取消主题传给检索。
4. **回复生成**：危机、纯图片等路径沿用现有安全策略；记忆上下文不能绕过行为决策和危机模板。
5. **成功后写入**：回复成功后，在用户消息已有 ID 的情况下整合候选。若与消息/积分同事务，失败必须整体回滚；若走 outbox，需持久化、幂等、重试和失败可观测性。
6. **避免双写双注入**：同一试点不要同时把旧 `persona_memory_text` 和新上下文重复注入。可选择旧读新不写、双写只旧读、灰度切换等明确阶段。
7. **删除链路**：会话、消息、账号删除同时调用新仓储；用户记忆管理接口只能按认证用户与当前角色操作。
8. **追踪**：记录候选数、实际创建/跳过数、召回 ID、共享标记、提示词长度和写入失败；不要记录敏感原文或密钥。
9. **验收**：先跑本模块测试，再补普通/SSE、失败回滚、断连、删除、危机、计费和多角色回归，最后做长期多轮盲评。

### 推荐事务时序

```text
当前用户消息
  -> 提取候选（不写库）
  -> 检索旧记忆 + superseding_subjects 遮蔽
  -> 安全策略与回复生成
  -> 用户/助手消息、积分、情绪记录准备落库
  -> 生产 MemoryRepository 在同一事务整合候选
  -> 一次提交
```

如果选择提交后异步整合，本轮回复只能使用旧记忆和当前原文，不得把尚未保存的候选伪装为已持久化事实。

## 12. 回退建议

- 关闭 v2 读写开关即可回到现有聊天、画像和 Wiki 行为；保留新表，不做破坏性回滚。
- 灰度期间若双写，回退后停止新读，再决定保留或清理新数据；不要自动恢复已被用户删除的旧事件。
- 本任务全部是新增文件，代码回退只需撤去本任务列出的文件；生产接入后的回退由 Codex 根据实际差异另行设计。

> AI生成
