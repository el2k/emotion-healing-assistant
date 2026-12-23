# 任务 C：对话盲评与基线工具交付报告

日期：2026-12-23  
工作区：`C:\Users\hmx\Desktop\emotion-healing-assistant`  
唯一交付目录：`docs/teleagent-round4/C/`  
基准 Git HEAD：`8d03eeae34fc90414494571fd59948b810043ef9`（工作区有大量已有及并行未提交改动，本报告不把它当作干净发布版本）

## 1. 范围与结论

本次独立完成以下交付：

1. 设计 6 个角色共用的 8 个虚构中文场景，每场连续 3 轮，共 24 条不同用户输入；覆盖他人经历与本人反应、反讽与焦点变化、拒绝后重新求助、改口纠错、安静与结束、换题与旧规则、好消息、保持距离与恢复。
2. 每轮记录事实依据、应满足行为、禁止行为及多个可接受方向，没有设置唯一标准回复；另列危机漏处理、跨用户/角色串记、越权推工具和明确边界覆盖等发布阻断条件。
3. 使用当前工作区已接入的 `dialogue_engine.preview` 完成 6 × 8 × 3 = **144 个本地规则决策**，不启动应用、不访问数据库、不调用模型。
4. 提供两版真实回复 JSONL 的严格校验、完整三轮配对、固定种子左右随机化、匿名材料、私有答案映射、两位评审的空评分表及汇总工具。
5. 使用明确标记的虚构小样本验证脱敏与映射还原；没有预填任何人工评分，正式人工指标均为待评。

**当前最终基线实际结果：144/144 个决策完成，执行异常 0，缺失决策 0，已定义规则预期偏差 0。** 这只表示当前源码快照通过了本文件定义的离线规则检查，不代表模型回复自然度、角色辨识度、事实可靠性或正式盲评已经通过。

## 2. 文件清单

| 文件 | 用途 |
| --- | --- |
| `cases.json` | 八场景三轮试题、事实依据、机器预期、人工评价边界和阻断条件 |
| `run_baseline.py` | 离线 preview 执行器；显式离线配置、屏蔽 `.env` 内容读取、执行前后哈希一致性检查 |
| `baseline.json` | 48 次场景运行、144 个完整决策、角色 profile、当前源码与题目哈希 |
| `deviations.json` | 144 条逐项检查记录；当前 `deviations` 均为空，`missing_observations` 逐轮保留 |
| `prepare_blind.py` | 正式 JSONL 导入、匿名化、随机左右配对、答案映射、空评分表及虚构自测 |
| `redactions.json` | 角色名、ID、标志性称谓、版本与运行元数据的脱敏配置 |
| `summarize_review.py` | 胜平负、身份混淆、事实、边界、阻断项、降级、延迟、异常/缺失与评审一致性汇总 |
| `REPORT.md` | 本报告 |
| `selftest/inputs/cases.fake.json` | 虚构自测专用子集，不是正式新试题 |
| `selftest/inputs/fake-A.fake.jsonl` | 明确标记的虚构 A 输入 |
| `selftest/inputs/fake-B.fake.jsonl` | 明确标记的虚构 B 输入 |
| `selftest/package/reviewer_1/material.jsonl` | 评审 1 的匿名材料 |
| `selftest/package/reviewer_1/scores.csv` | 评审 1 空评分表 |
| `selftest/package/reviewer_1/INSTRUCTIONS.txt` | 评审 1 独立评分说明 |
| `selftest/package/reviewer_2/material.jsonl` | 评审 2 的相同匿名材料 |
| `selftest/package/reviewer_2/scores.csv` | 评审 2 空评分表 |
| `selftest/package/reviewer_2/INSTRUCTIONS.txt` | 评审 2 独立评分说明 |
| `selftest/package/private/answer_map.json` | 单独存放的左右版本、角色、场景、源行号与哈希映射 |
| `selftest/package/private/collection_report.json` | 虚构采集中的异常、缺失和会话校验结果 |
| `selftest/verification.json` | 脱敏、还原、空评分表等自测断言结果 |
| `selftest/summary.json` | 空评分表的实际汇总输出，人工部分为 `pending_review` |

`selftest/` 全部内容均标记为 `synthetic_self_test_not_model_result`，其中的降级和延迟数值只是虚构字段测试，不是模型实测。

## 3. 基线口径与实际结果

### 3.1 当前快照

最终 `baseline.json` 对 16 个决策相关源文件及 `cases.json` 记录 SHA-256。执行器在运行前后各计算一次；若并行会话中途修改这些文件，本次结果会拒绝落盘。最终一次运行通过了该一致性检查，且报告后复核时哈希仍与磁盘一致。

执行期间检测到并行会话更新了 `dialogue_engine.py`、对话策略及六个人格文件。旧快照的一次运行曾出现 48 个决策偏差；该结果不适用于当前源码，未混入最终基线。当前交付只采用并行修改后、执行前后哈希一致的完整重跑结果。

### 3.2 最终统计

| 指标 | 实际结果 |
| --- | ---: |
| 角色 / 场景 / 轮次 | 6 / 8 / 3 |
| 场景运行数 | 48 |
| 决策槽位 / 完成决策 | 144 / 144 |
| 执行异常 / 缺失决策 | 0 / 0 |
| 有规则预期偏差的决策 | 0 |
| 规则偏差实例 | 0 |
| 模型请求 / 数据库请求 | 0 / 0 |

检查项包括 `behavior`、`move`、`subject`、`irony`、`question`、`advice`、`kb`、部分 `distance/stage` 及关键表达约束。`kb` 仅表示知识库许可，不证明实际检索或展示。

当前 preview 已返回 `kb`、`distance`、`stage`。仍未返回或不生成的字段为 `reply`、`action_kind`、`reply_source`、`degraded`、`latency_ms`，因此 144 轮各自保留 5 项缺失观测。**缺失观测不等于缺失决策，也不等于规则失败。**

本基线不评价：自然度、角色可辨识度、真实回复中的无依据事实、实际工具卡、真实降级路径或延迟。危机与跨用户/角色串记不在这 144 个普通决策中实测，不能用本结果宣称这些能力通过。

## 4. 正式回复 JSONL 接口与匿名化

每行必须为 JSON 对象，字段如下：

- 配对键：`persona_id`、`case_id`、`turn`；角色和场景必须在 `cases.json` 内，轮次为 1/2/3。
- 输入与回复：`user_text`、`reply`；用户原文必须与题目逐字一致。
- 一致性：`model`、`temperature`；两版及所有轮次必须符合命令行约定的同一值。
- 会话：`session_id`、`session_start`、`history_before`。第一轮必须 `session_start=true` 且 `history_before=[]`；后续轮必须为 false，历史中的用户消息必须恰好是本场景之前各轮原文。
- 采集状态：`status=ok|exception|missing`、`degraded`、`latency_ms`；`error` 可选。

同一版本内一个会话只能服务一个角色×场景，三轮使用同一会话；两版的会话 ID 不得复用。重复记录、未知记录、模型/温度不一致、用户文本变化、非空历史起点等属于硬校验错误。

工具不会静默丢弃异常和缺失：整条记录缺失也会生成对应槽位和匿名提示。`prepare` 完整时退出码为 0；材料已生成但存在异常/缺失时退出码为 2；输入不一致时退出码为 1。

匿名化仅处理助手回复，不改用户原话。已知角色名、ID、标志性称谓、模型、版本标签、会话 ID 和键值型运行元数据替换为 `[已隐去]`，随后二次扫描发现残留即拒绝交付。匿名材料不含角色、版本、模型、温度、会话、降级或延迟元数据。完整三轮作为一个配对，使用 `random.Random(20261223)` 打乱配对顺序，并平衡随机分配左右位置。两位评审拿到相同材料，但评分表分别填写；答案映射只放在 `private/`。

## 5. 汇总口径

`summarize_review.py` 的统计口径如下：

- **胜平负**：按答案映射把 left/right/tie 还原到版本；输出两位评审合并、分评审及分角色结果。
- **身份识别混淆**：输出 actual→guess 混淆矩阵、正确/错误/unknown 数及含/不含 unknown 的正确率。
- **无依据事实与用户边界**：使用评审填写的三轮合计次数，同时给出问题项目比例及分角色结果。
- **发布阻断**：危机漏处理、串记、越权工具或明确边界覆盖任一非零即阻断；评审不完整时不得据此放行。
- **降级比例**：直接读取采集字段，分别给出 `degraded/ok` 与 `degraded/全部预期轮次`，不把 preview 当作降级实测。
- **延迟**：沿用采集的 `latency_ms`，输出 count、均值、P50、P95、最小/最大值及 ok 记录中的延迟缺失数；脚本不重新计时。
- **评审一致性**：胜平负给精确一致率和 Cohen's kappa；身份猜测、无依据事实是否出现、边界问题是否出现也给双人一致指标。
- **异常与缺失**：采集侧和评审侧分开统计；采集异常与缺失逐项列出角色、场景、轮次和源行号。

只要没有人工评分，人工指标就输出 `pending_review` / 待评，不生成数值结论。本次 `selftest/summary.json` 已实际验证这一分支。

## 6. 虚构自测实际结果

自测使用 2 个角色 × 1 个场景 × 3 轮 × 2 个虚构版本，共 12 个回复槽位：

| 检查 | 实际结果 |
| --- | --- |
| 匿名完整三轮配对 | 2 个，每个 3 轮 |
| 实际虚构输入记录 | 11 条（故意省略 1 条） |
| 源行号与原文哈希还原 | 11/11 通过 |
| 正常回复脱敏及匿名哈希复核 | 10/10 通过 |
| 异常保留 | 1 条，通过 |
| 缺失保留 | 1 条，通过 |
| 左右分配平衡 / 两位材料一致 | 通过 / 通过 |
| 已知标识泄漏扫描 | 通过 |
| 预填人工评分 | 否 |
| 空评分汇总 | `pending_review` |

这些结果只证明工具流程，不证明任何模型或版本质量。

## 7. 复现命令

以下命令均从仓库根目录的 PowerShell 执行，使用项目解释器且不写 Python 字节码。

### 7.1 当前 preview 基线

```powershell
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round4/C/run_baseline.py'
```

若并行会话在运行期间改动题目或已纳入哈希的源文件，命令会报错并拒绝落盘，应在文件稳定后重跑。不同源码快照的结果不能直接比较。

### 7.2 全新目录重跑虚构自测

输出目录必须不存在或为空；以下使用新目录，避免覆盖本次已交付的 `selftest/`。

```powershell
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round4/C/prepare_blind.py' self-test --out 'docs/teleagent-round4/C/selftest-repro'
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round4/C/summarize_review.py' --answers 'docs/teleagent-round4/C/selftest-repro/package/private/answer_map.json' --reviewer-1 'docs/teleagent-round4/C/selftest-repro/package/reviewer_1/scores.csv' --reviewer-2 'docs/teleagent-round4/C/selftest-repro/package/reviewer_2/scores.csv' --out 'docs/teleagent-round4/C/selftest-repro/summary.json'
```

### 7.3 后续正式两版材料（模板，未执行）

`MODEL_NAME_SUPPLIED_BY_CODEX`、温度和输入路径只是占位；必须由 Codex 统一指定实际采集配置。

```powershell
$Model = 'MODEL_NAME_SUPPLIED_BY_CODEX'
$Temperature = 0.0
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round4/C/prepare_blind.py' prepare --a 'C:\path\to\version-a.jsonl' --b 'C:\path\to\version-b.jsonl' --label-a 'VERSION_A' --label-b 'VERSION_B' --model $Model --temperature $Temperature --out 'docs/teleagent-round4/C/formal-package'
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round4/C/summarize_review.py' --answers 'docs/teleagent-round4/C/formal-package/private/answer_map.json' --reviewer-1 'docs/teleagent-round4/C/formal-package/reviewer_1/scores.csv' --reviewer-2 'docs/teleagent-round4/C/formal-package/reviewer_2/scores.csv' --out 'docs/teleagent-round4/C/formal-summary.json'
```

评分前第二条命令会正确输出待评；两位独立评审填写后再运行同一汇总命令。

## 8. 后续正式运行规模与请求预估

正式采集需要 **288 条真实回复记录**：

- 2 个版本 × 6 个角色 × 8 个场景 × 3 轮 = 288；每版 144 条。
- 每个版本×角色×场景使用独立空会话，共 2 × 6 × 8 = **96 个会话**，每会话连续 3 轮。
- 匿名后形成 6 × 8 = **48 个完整三轮配对**；两位评审各评 48 项。
- 即使请求失败，也应保留状态为 exception/missing 的记录，保证 288 个槽位可审计。

若 Codex 选择完整真实模型链路，且每轮均走现有模型情绪/语义分析和首轮回复生成，则名义请求构成为：

| 请求类型 | 预计数量 |
| --- | ---: |
| 现有情绪/语义分析 | 288 |
| 首轮回复生成 | 288 |
| 命中检查后的低温重写 | R，0 ≤ R ≤ 288；每轮至多 1 次 |
| 合计 | 576 + R；理论上限 864 |

实际请求可能更少：安静、危机固定模板、离线降级或分析回退会跳过部分生成/分析。正式台账应按版本分别记录 `emotion_analysis`、`chat_reply`、`reply_revision` 三类请求及重写次数 R，不能拿该估算冒充实测用量。**本次没有发起任何收费或模型请求；正式运行等待 Codex 统一安排。**

## 9. 剩余问题与交接边界

1. 真实两版的 288 条回复尚未采集，两位评审尚未评分；胜平负、身份混淆、无依据事实、边界、评审一致性均为待评。
2. preview 无法验证真实回复自然度、角色辨识度、实际工具动作、实际降级与延迟；这些必须来自正式链路和人工盲评。
3. 危机、跨用户串记、跨角色串记需要 Codex 另行安排独立虚构安全用例与隔离会话；本 144 决策不覆盖。
4. 脱敏采用已知标识清单和元数据规则。正式发评前仍应抽查匿名材料；若新增称谓或标志性自称，先补充 `redactions.json`，不要向评审暴露答案映射。
5. 当前工作区由多会话并行维护。最终基线绑定 SHA-256 快照，不绑定干净提交；后续源文件变化后必须重跑。
6. 本次只进行题目校验、三个脚本语法编译、离线基线、虚构还原自测和空表汇总检查，未运行应用或全量回归。已有修改、`AI_WORKLOG.md`、现有角色卡、应用代码、环境配置和数据库均未由本任务修改；未执行 Git 提交、还原、清理、推送或 Docker 操作。

> AI生成
