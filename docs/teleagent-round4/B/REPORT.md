# 任务 B 交付报告 · 关系状态与边界

会话：TeleAgent 协作会话（任务 B）。日期：2026-12-23。
范围：仅新增 `docs/teleagent-round4/B/`，未接入生产。
运行环境：`backend\.venv\Scripts\python.exe -X utf8`（Python 3.12.13）。
素材：全部虚构中文场景对应的结构化信号；未读密钥/真实用户聊天，未外发数据，未调用收费接口。
**本报告所有结果均为离线纯函数测试，非模型实测。**

## 1. 文件清单（本轮新增，均在唯一写入目录内）

| 文件 | 作用 |
| --- | --- |
| `docs/teleagent-round4/B/relationship.py` | 纯函数状态机，唯一入口 `transition(previous, signals) -> dict` |
| `docs/teleagent-round4/B/test_relationship.py` | 离线 unittest，53 项，无 DB/网络/pytest 依赖 |
| `docs/teleagent-round4/B/INTEGRATION.md` | 给 Codex 的最小接入表（旧状态映射/提交时机/轨迹枚举/回退/隔离/信号来源） |
| `docs/teleagent-round4/B/REPORT.md` | 本报告 |

未修改任何其他文件、`AI_WORKLOG.md`、现有角色卡、应用代码、环境配置或数据库；
未执行 git 提交/还原/清理/推送/Docker。`git status --short` 中其余改动均为他人未提交工作，已保留。

## 2. 复现命令（仓库根目录 PowerShell）

```powershell
# 离线测试（真实退出码 0；unittest 进度走 stderr，PowerShell 直接跑会误报 NativeCommandError）
backend\.venv\Scripts\python.exe -X utf8 docs\teleagent-round4\B\test_relationship.py

# 取真实退出码（避免 stderr 假象）
cmd /c "backend\.venv\Scripts\python.exe -X utf8 docs\teleagent-round4\B\test_relationship.py > .temp\b_test_out.txt 2>&1"
"TEST_EXIT=$LASTEXITCODE"

# 语法编译自检
backend\.venv\Scripts\python.exe -X utf8 -m py_compile docs\teleagent-round4\B\relationship.py docs\teleagent-round4\B\test_relationship.py
```

## 3. 实际结果

- 离线测试：`Ran 53 tests ... OK`，真实退出码 `TEST_EXIT=0`。
- 语法编译：`COMPILE_EXIT=0`（relationship.py 与 test_relationship.py 均通过）。
- 转移表演示（纯函数实际输出，节选）：

```
== 多轮生命周期（nuan）==
普通问候         -> stage=first_meeting distance=normal   reason=initial                changed=False
本人显式熟悉     -> stage=familiar      distance=normal   reason=familiar_set           changed=True
本人显式信任     -> stage=trust         distance=normal   reason=trust_set              changed=True
要求保持距离     -> stage=user_distance distance=reserved reason=distance_set           changed=True
距离期间换题     -> stage=user_distance distance=reserved reason=no_signal_keep         changed=False
礼貌不用客气     -> stage=user_distance distance=reserved reason=politeness_no_effect   changed=False
显式撤回距离     -> stage=trust         distance=normal   reason=distance_revoked       changed=True
本人明确不信任   -> stage=user_distance distance=reserved reason=distrust_set           changed=True
撤回不信任距离   -> stage=first_meeting distance=normal   reason=distance_revoked       changed=True

== 六角色隔离：仅 nuan 升级 ==
nuan=trust；yui/mama/sister/hinata/zhongli=first_meeting

== 四类话语区分 ==
不用客气        -> first_meeting  reason=politeness_no_effect
我信任你        -> trust          reason=trust_set
我不信任你      -> user_distance  reason=distrust_set
她说她信任你    -> first_meeting  reason=non_self_source_ignored
她说「我信任你」-> first_meeting  reason=non_self_source_ignored
```

### 测试覆盖（53 项，按类）

- 基本契约：输出含有界枚举/必需键、不发放权限、首轮默认、纯函数不改入参、无全局可变状态。
- 多轮转移表：完整生命周期 + 10 行显式 (上一状态, 信号)→(stage, distance, reason) 表。
- 弱证据不升级：十轮无信号仍首见；轮数/情绪/付费/上线时长/脆弱经历被忽略；非布尔真值信号被忽略。
- 距离优先：问候/换题/助手自称熟悉/礼貌/信任均不解除 reserved；仅显式撤回解除并恢复书签。
- 话语区分：不用客气 / 我信任你 / 我不信任你 / 她说她信任你（转述）/ 引述 / 撤回信任 / 撤回距离。
- 重复与矛盾：重复距离/信任幂等（changed=False）；距离>信任、不信任>保持距离、撤回距离>新升级、熟悉不使信任降级。
- 隔离：角色切换独立 lineage、会话切换默认首见、距离不跨角色泄漏、六角色独立。
- 未提交与危机：未提交/中断冻结、危机旁路冻结、危机不解除距离、危机先于主体与信号。
- 修复与恢复：修复回退一级、修复不解除 reserved、显式恢复。
- 非法输入与未知：None/非 dict/非法 stage/distance 保守重置、非 dict 信号默认、未知键忽略、非法 source 归 unknown、非布尔 committed 失败关闭、缺书签默认、证据缺失保持。

## 4. 设计要点（对照任务要求）

1. 接口 `transition(previous, signals) -> dict`，输出含 `stage/distance/reason_code/changed`（另含 version/resume_stage）。
   类型、默认值、非法输入处理见模块 docstring 与 `_sanitize_*`；非法一律保守重置、不抛异常。
2. 兼容 `first_meeting/familiar/trust/user_distance` 四档，与六角色 JSON `relationship` 字段一一对应。
   有限可解释转换，**无亲密分**；升级只认本人显式核实信号，不凭轮数/情绪/付费/上线/脆弱经历。
3. 保持距离优先；问候/换题/助手自称熟悉/礼貌不解除；区分四类话语与撤回；支持降级、误会修复、显式恢复。
4. 不发放追问/建议/工具/写记忆权限（输出无这些键）；危机旁路冻结，不替代危机逻辑。
5. 隔离按 (user_id, persona_id, session_id)；当前仅会话内，跨会话需用户许可（未实现）。
6. 状态/日志只含枚举，不含原话、昵称、私密事实。

## 5. 剩余问题与限制

- **未接入生产**（按要求）。`build_relationship_signals`（原话→已核实信号）与
  `_latest_relationship_state`（读兄弟键）需 Codex 在上游补；本目录只交付纯函数与离线测试。
- **信号核实依赖上游**：模块不做文本解析。「她说她信任你」须由上游置 `source=reported`
  （复用 `mask_quotes/mask_reported_wills` 与主体识别）；若上游误标 `source=self`，模块无法自行辨别。
- **familiar/trust 实际触发频率取决于上游**：现有 `dialog_policy` 无「显式熟悉/信任」抽取器，
  接线前这两档可能很少触发——这是保守设计的预期，需上游补抽取并做隐藏角色名盲评后再评估。
- **resume_stage 为单书签**：只记最近一次被施加距离前的 stage；多次距离往复不保留完整历史（可解释、够用）。
- **repair 仅回退一级**：trust→familiar→first_meeting，不恢复到任意指定历史态。
- **跨会话沿用未实现**：需用户显式许可后再设计，本轮不涉及。
- 未做模型实测/盲评；53 项均为离线纯函数断言。下一步建议：Codex 审阅接入表 → 补上游信号抽取 →
  固定模型、隐藏角色名做 6 角色 × 8 场景 × 3 轮盲评，重点验主体归属、距离优先、撤回/修复、无弱证据升级。

## 6. 回退方式

模块为纯函数 + JSON detail 键，无新表/新列/无迁移。建议开关 `RELATIONSHIP_STATE_ENABLED`（默认 false）；
关闭即不调用 `transition`，`enrich` 沿用现有 stage 逻辑。移除调用即彻底回退；坏数据由 `_sanitize_previous` 自愈。
详见 `INTEGRATION.md` 第 8 节。

> AI生成
