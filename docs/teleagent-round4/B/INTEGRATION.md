# 关系状态模块 · 接入说明（给 Codex）

对象：`docs/teleagent-round4/B/relationship.py`，纯函数 `transition(previous, signals) -> dict`。
当前**未接入生产**，本说明只描述最小接入方式，供 Codex 审阅后决定何时接线。
模块无数据库、无网络、无全局可变状态；不发放任何权限；不替代危机逻辑。

## 1. 模块产出与消费

- 产出（全新 dict）：`stage`、`distance`、`reason_code`、`changed`、`version`、`resume_stage`。
  - `stage ∈ {first_meeting, familiar, trust, user_distance}`
  - `distance ∈ {normal, reserved}`
  - `reason_code` 为有界枚举（见模块 `REASON_CODES`），只解释转换，不含原话。
  - `changed` 为布尔，供轨迹/去重，**不必持久化**。
  - `resume_stage` 是「被施加距离前的 stage」书签，仅供显式撤回时恢复，**不是亲密分**，可持久化但不必上轨迹。
- 消费：`enrich` 用 `stage` 选 `card.relationship.<stage>` 的表达分寸文案（六个角色 JSON 均有这四档）。
  **权限（allow_question / allow_advice / kb / 工具 / 写记忆）仍由 `dialog_policy.decide` 决定，本模块不参与。**

## 2. 旧状态如何映射（启用后首轮）

旧逻辑里只有 `distance` 真正持久（存在 `policy_state.distance`）；`stage` 每轮由
`enrich` 凭「用户消息 ≥3 轮」和正则临时重算，**不持久、且来自弱证据**。因此迁移要保守：

| 旧字段 | 旧值 | 新 relationship 初始化 | 理由 |
| --- | --- | --- | --- |
| `policy_state.distance` | `reserved` | `distance=reserved, stage=user_distance, resume_stage=first_meeting` | 距离优先，直接沿用 |
| `policy_state.distance` | `normal` / 缺失 | `distance=normal, stage=first_meeting` | 不继承旧 familiar/trust |
| `action.stage` / `flow.relationship` | `familiar` / `trust` | **不直接继承**，重置 `first_meeting` | 旧值来自轮数/正则弱证据，须由本轮显式信号重新建立 |
| 无旧状态 | — | `initial_state()` → `first_meeting / normal` | 首轮默认 |

> 关键：不要把旧 `flow.relationship` 的 `familiar/trust` 当作既成事实搬进来。
> 新模块只认本人显式、已核实信号；历史弱证据升级一律归零重建立。

## 3. 状态存哪里、何时提交

- **存储位置**：助手消息 `detail` 里新增**兄弟键** `relationship_state`，与 `policy_state` 并列。
  - 不要塞进 `policy_state` 内部：`dialog_policy._clean_state` 只保留默认六键
    （version/topic/advice_preference/question_preference/last_behavior/correction），
    塞进去的 `relationship` 会在下一轮 `decide` 时被丢弃。
  - `relationship_state` 只持久化 `{version, stage, distance, resume_stage}`；`changed/reason_code` 不落库。
- **读取**：仿 `chat_service._latest_policy_state`，新增 `_latest_relationship_state(db, session_id)`，
  取当前会话最近一条**已提交**助手消息 `detail.relationship_state`；坏数据/缺失按 `None`（首轮）。
- **提交时机**：与 `policy_state` 完全一致——只在 `_persist` 组装、`db.commit()` 成功的那一轮写入。
  复用现有扣费事务，不新增事务、不新增表、不新增列（只是 JSON detail 键）。
- **不写关系状态的情况**（冻结，沿用上一状态或不写）：
  - 危机 `high_risk`（关系让位安全处置）；
  - 纯图片 `image_only`；
  - 未提交 / 中断 / 回滚的回合（`committed=False`）。
  实现上：仅当 `not high_risk and content.strip() and 本轮将提交` 时调用 `transition`；
  其余路径不调用、不写 `relationship_state`。

## 4. 隔离（按用户 × 角色 × 会话）

- 状态 lineage 键 = `(user_id, persona_id, session_id)`。模块自身无状态，隔离由调用方保证：
  只把**同一用户、同一角色、同一会话**的上一 `relationship_state` 传进 `transition`。
- **角色切换**：`persona_id` 变 → 取该角色自己的 lineage，不串用另一角色的 stage/distance。
- **会话切换**：新会话默认 `first_meeting`。**当前仅会话内持久**。
- **跨会话沿用**：必须先取得用户**显式许可**，本模块不实现；未许可前不得把旧会话关系带入新会话。
- 删除会话时，随该会话助手消息一并删除其 `relationship_state`（无独立存储，无需额外清理）。

## 5. 哪些枚举可上轨迹（flow）

只放有界枚举/布尔，**绝不放原话、昵称、私密事实**：

| flow 键 | 值 | 说明 |
| --- | --- | --- |
| `flow.relationship` | `stage` | 复用现有键，改由新模块供给 |
| `flow.relationship_distance` | `distance` | 新增，`normal/reserved` |
| `flow.relationship_reason` | `reason_code` | 新增，有界枚举 |
| `flow.relationship_changed` | `changed` | 新增，布尔，可选 |

- `reason_code` 是枚举字符串，天然不含用户原话；不要另造「理由描述」把原话拼进去。
- `resume_stage` 可不上轨迹（内部书签）。
- 日志/轨迹同样只记枚举，不记昵称、称呼、私密事实、消息原文。

## 6. 信号从哪来（上游职责，模块不做文本解析）

`transition` 只吃**结构化、本轮已核实**信号。把原话核实成信号是上游的事：
复用 `semantic_understanding.rules.mask_quotes / mask_reported_wills` 与主体识别，
确保 `source` 正确、引述/转述/反讽不被当成本人意愿。建议映射（供上游实现/盲评）：

| 用户原话（示例） | 核实后信号 | source |
| --- | --- | --- |
| 「别套近乎」「保持距离」「别太亲近」 | `keep_distance=True` | self |
| 「我不信任你」 | `distrust=True` | self |
| 「我信任你」「我愿意相信你」 | `trust=True` | self |
| 「跟你聊挺放松」「我们算熟了」 | `familiar=True` | self |
| 「不用保持距离了」「可以亲近些」 | `revoke_distance=True` | self |
| 「我收回刚才说信任你的话」 | `revoke_trust=True` | self |
| 「不用客气」 | `politeness=True`（仅礼貌） | self |
| 「我不是那个意思」（纠正被误读的表达） | `repair=True` | self |
| 「她说她信任你」 | 任意关系信号均无效 | reported |
| 「她说『我信任你』」 | 任意关系信号均无效 | quoted |
| 助手自称「我们很熟了」 | 无效 | assistant |
| 普通问候 / 换话题 / 三轮聊天 / 负面情绪 / 付费 / 持续上线 / 脆弱经历 | **不是信号**，不传 | — |

- `crisis` 来自 `emotion.high_risk`；`committed` 来自本轮是否进入提交事务。
- 矛盾信号优先级（模块内已实现）：距离 > 信任；不信任 > 保持距离；撤回距离 > 新升级。
- 证据缺失（无本人有效信号）→ 保持上一状态，`reason=no_signal_keep`，不臆测更近。

## 7. 最小接线伪代码（仅供审阅，未写入生产）

```python
# chat_service，在 decide 之后、enrich 之前；仅当 settings.RELATIONSHIP_STATE_ENABLED
if use_policy and not high_risk and content.strip():
    prev_rel = _latest_relationship_state(db, session_id)      # 读兄弟键
    signals = build_relationship_signals(content, frame, emotion)  # 上游核实，含 source/committed
    rel = relationship.transition(prev_rel, signals)           # 纯函数
    # enrich 用 rel["stage"] 选表达分寸；权限仍由 decision 决定，不改
    # 持久化：assistant_detail["relationship_state"] = {
    #     "version": rel["version"], "stage": rel["stage"],
    #     "distance": rel["distance"], "resume_stage": rel["resume_stage"]}
    # 轨迹：flow["relationship"]=rel["stage"]; flow["relationship_distance"]=rel["distance"];
    #       flow["relationship_reason"]=rel["reason_code"]
```

`build_relationship_signals` 与 `_latest_relationship_state` 需由 Codex 在上游补；
本目录只交付纯函数与离线测试，不含这两段生产代码。

## 8. 如何回退

- **开关**：建议新增 `settings.RELATIONSHIP_STATE_ENABLED`（默认 `false`）。
  `false` → 不调用 `transition`，`enrich` 沿用现有 stage 逻辑，完全回到当前行为。
- **零迁移**：模块只是 JSON detail 键 + 纯函数，无新表/新列/无 Alembic。
  移除调用即彻底回退；已写入的 `relationship_state` 键不被旧代码读取，自然失效。
- **坏数据自愈**：`transition` 对非法 `previous` 保守重置 `first_meeting/normal`
  （`reason=invalid_previous_reset`），不会抛异常打断聊天。
- **危机/计费不受影响**：关系模块不触碰危机模板、扣费事务、`policy_state` 六键。

## 9. 边界复述（验收对照）

- 不凭三轮聊天/负面情绪/付费/持续上线/脆弱经历升级。✅（这些不是信号键）
- 保持距离优先；问候/换题/助手自称熟悉/礼貌客套不解除。✅
- 区分「不用客气」「我信任你」「我不信任你」「她说她信任你」与撤回。✅
- 允许降级、误会修复、显式恢复。✅
- 不发放追问/建议/工具/写记忆权限；不替代危机逻辑。✅
- 状态/日志不含原话、昵称、私密事实。✅（只输出枚举）

> AI生成
