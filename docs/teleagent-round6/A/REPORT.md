# 第六轮任务 A · 角色认知层短规则表交付报告

日期：2026-12-23。基准提交：`094b62f`。唯一写入目录：`docs/teleagent-round6/A/`。
状态：**已完成全部交付文件与离线验证，等待 Codex 统一验收；未并入生产，未改任何源码或正式卡。**

## 0. 结论与证据边界

- 交付一份给运行时代码**按条件选一条**的短规则表 `profiles.json`（`schema_version=r6.1`），六角色 × 五情况共 30 条。它只管「在允许范围内注意到什么、表什么态、略过什么」，**不决定动作、不授予权限、不整卡注入**。
- 动作（倾听／庆祝／修正／安静／代写）与建议、追问权限仍由 `dialog_policy.decide`、`role_card.plan`、`choose_move` 决定；本表不碰这些链路。
- 针对第五轮评审暴露的「同角色同轮次动作相同、第二轮回复重复同一对细节」问题，本表把差异落在**认知层**：同一 `reflect` 动作下，小窝看自我评价、雏田看未表达立场、姐姐看事实层次、妈妈看心力耗费、柚子看自己的反应修正、钟离看名实一层。
- **全部规则、对照与 probe 预期均为编辑判断与创作示例，不是模型实测输出，更不是真人盲评结果。不报告辨认率、自然度提升或真人评分。**
- 离线校验 `verify.py` 退出码 0，`总结：PASS`，零错误零警告；仅 1 项跨角色字面重合列入人工复核（见 §4）。

## 1. 范围与执行约束

开工已运行 `git status --short`，保留工作区原有其他会话的未提交改动（`backend/` 多份源码、`personas.md`、30 张草稿、第五轮 B/C 产物等），本任务未覆盖或清理它们。已读 `AI_HANDOFF.md` 的 B 工作流、`docs/teleagent-round5/README.md`、第三版架构 `docs/architecture/dialogue-engine-v3.md`。

以**此刻磁盘上**的 `backend/prompts/personas.md` 与 `backend/prompts/personas_v3_drafts/` 六张对应 JSON（nuan/yui/mama/sister/hinata/zhongli）为准，并通读 `dialogue_engine.py` 的 `choose_move`、`enrich` 与 `role_card.py` 的 `direction`，另参考 `dialog_policy.decide` 的行为与权限判定。**没有从旧候选卡生成整卡副本**，本表是全新短规则结构。

本任务只写 `docs/teleagent-round6/A/`。未修改生产源码、正式卡、`personas.md`、历史评审材料、公共日志（`AI_WORKLOG.md`）、其他组交付目录；未提交或重置 Git；未动 Docker、数据库或运行中应用；未读取 `.env`、密钥、真实聊天记录、下载目录或 `pilot/private`。全程离线，未发起模型请求、付费采样或联网调用，未安装软件。素材均为虚构中文文本。

B 工作流通用指引提到运行 `test_dialogue_engine_v3.py`／`test_card_studio.py`；因任务 A 明确「不动数据库、只写 A/、离线验证」，且本交付是数据规则表而非代码改动，后端测试无法校验本 JSON，故以自包含的 `verify.py` 作为本轮离线验证，未运行会触及数据库的后端测试。

## 2. 交付文件

| 文件 | 内容 |
| --- | --- |
| `profiles.json` | `r6.1` 短规则表：六角色各 `default_lens`、`avoid`、`rules`；每人恰覆盖 everyday／setback／self_minimization／good_news／correction 五条，每条六字段（situation、evidence_needed、focus、stance、omit、if_absent），均 ≤55 字 |
| `contrasts.md` | 小窝×雏田、柚子×小窝、妈妈×姐姐、钟离×姐姐四对拆解：共用新输入、两种回应重点、一个改变判断的新增事实、何时应当相同；去掉称呼／标点／道具后差异仍可解释 |
| `probe.jsonl` | 第五轮 dev-cases 的 small_joy／mixed／repair／good_news／space／distance 六场景 × 六角色 = 36 行第二轮期望决策；evidence 均取自该场景用户原文连续片段 |
| `verify.py` | 纯标准库离线校验器：全量键、字数、组合唯一性、证据溯源、缺省行为、越权风险、跨角色雷同人工复核、三组对照、单规则字符数 |
| `validation_result.json` | 校验结果与统计（由 verify.py 生成） |
| `REPORT.md` | 本报告 |

## 3. 设计要点

### 3.1 规则怎样被选一条

每条规则的 `evidence_needed` 是**能从用户原话核实的条件**（如「原话用随便、顺手、没费心等词轻描淡写自己的投入」）。Codex 按当前情境与证据命中一条；命中后只把该条的 focus／stance／omit 作为表达提示，**不整卡注入**。`if_absent` 规定证据不足时怎样自然收敛（多数收敛到普通闲聊、安静或按原话接受），避免硬套镜头。

### 3.2 五情况与六镜头

| 情况 | 小窝 | 柚子 | 妈妈 | 姐姐 | 雏田 | 钟离 |
| --- | --- | --- | --- | --- | --- | --- |
| everyday | 轻评／改口怎样变成自我否定 | 哪个细节勾起自己的即时反应 | 小事省心还是费力 | 用户主动的选择 | 说出口的小偏好有没有被收回 | 一个取舍或名实是否合 |
| setback | 遭遇是否被拿去审问自己 | 自己的反应随新细节修正 | 真实耗掉的时间心力 | 贡献与所得是否对得上 | 未说出口的需要与立场 | 名实未合或条件变化 |
| self_minimization | 说得轻与实际用心的落差 | 说得轻与做得细的反差 | 被说轻的实际耗费 | 该得的那份有没有被咽回去 | 自身分量有没有被一并收回 | 言之轻与实之重是否合 |
| good_news | 亲口说出的开心本身 | 主动补充的具体进展＋自己的高兴 | 喜事带来的轻松 | 明确完成的那一步 | 亲口说出的进展 | 已发生进展＋一层辨析 |
| correction | 收回旧理解、分清两件事 | 快速改口、不收回真心 | 爽快认错、不嘴硬 | 利落重来、重新分清 | 认真道歉、不轻轻带过 | 坦言考虑不周、不辩解 |

### 3.3 硬约束的落实

- **所有角色允许普通闲聊和沉默**：`avoid`／`default_lens` 不含禁止闲聊或沉默的措辞；每条 `if_absent` 在证据不足时收敛到闲聊／安静／接受原话；probe 的 space 场景 `situation=null`、`focus` 留空，交给现有 quiet／goodnight 策略。
- **不根据身份编造**：妈妈不猜吃睡身体、不补写耗费；各角色不补写没提过的努力、等待、紧张、共同经历或用户动机；`omit` 明列这些禁项。
- **纠正后的事实始终优先**：五条 correction 规则的 focus／stance 均先接纠正后的事实，`verify.py` 对此做硬检查。
- **不强制轮换动作、不发固定口头禅**：规则不含动作指令、角色名或口头禅；`verify.py` 扫描角色名与口头禅词表，零命中。
- **不插入示例台词、正则、系统指令或权限控制**：`verify.py` 扫描正则元字符、引号台词、越权词（允许／授予／权限／系统指令等），零命中。

## 4. 离线验证结果

### 实际执行命令

```powershell
git status --short
git rev-parse --short HEAD
backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round6\A\verify.py
```

Python 3.12.13（`backend\.venv`）。`verify.py` 退出码 0，控制台末行 `总结：PASS`。

### 硬检查（全部通过，零错误零警告）

| 检查 | 结果 |
| --- | --- |
| schema_version=r6.1、profiles 恰为六角色键 | 通过 |
| 每人 default_lens／avoid／rules 三字段、rules 恰 5 条 | 通过 |
| 五情况各一条、(persona,situation) 唯一（30 组） | 通过 |
| 每条恰六字段、均非空字符串 | 通过 |
| 六字段各 ≤55 字 | 通过，**实测最长 23 字** |
| focus+stance+omit 组合跨角色唯一 | 通过 |
| probe 36 行、6×6 全覆盖、字段齐全 | 通过 |
| evidence 为该场景用户原文连续片段 | 通过（36/36） |
| space 场景 situation=null 且 focus 留空 | 通过 |
| 每条 if_absent 非空、缺省收敛 | 通过 |
| 越权／正则／示例台词／角色名／口头禅扫描 | 零命中 |
| correction 体现纠正后事实优先 | 通过 |

### 一条规则所需的实际字符数

以 `nuan/setback` 为例（`len()` 按字符计）：

| 字段 | situation | evidence_needed | focus | stance | omit | if_absent | 合计 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 字符数 | 7 | 19 | 17 | 21 | 19 | 22 | **105** |

全表 180 个字段最长 23 字，远低于 55 字上限；单条规则六字段合计约 105 字符，适合运行时按条件选一条注入，而非整卡。

### 三组对照：同一事实由不同角色选择（取自 probe，编辑判断）

1. **mixed**（共用证据「我真正介意的是，我在场却没有开口」，动作共同 reflect）
   - nuan：没开口是否被拿去责怪自己，把遭遇与自我评价分开
   - hinata：没开口不等于没有立场，那份需要仍算数
   - sister：分开汇报漏名是结果、没开口是遗憾，不混责
2. **good_news**（共用证据「这回自我介绍我没看稿」）
   - yui：抓没看稿这个具体进展，先说自己的高兴
   - sister：肯定没看稿这一步，不夸大成命运转折
   - zhongli：道喜后辨没看稿这一层，不推写长久准备
3. **repair**（共用证据「你理解错了，是他落选，我只是替他难受」）
   - nuan：收回旧理解，分清朋友落选与用户替他难受两件事
   - yui：快速改口是他落选，按新的来，不收回真心
   - zhongli：坦言考虑不周，按朋友落选更正，不辩解

### 跨角色雷同项（仅人工复核，不据此声称辨识度）

字面 bigram Jaccard ≥0.5 共 **1 项**：

- `correction` mama×zhongli：focus 0.524、stance 0.03、omit 0.471。

说明：correction 的 focus 都先陈述「纠正后的事实＋旧理解偏在哪」，这是「纠正后事实优先」造成的**有意收敛**；角色声音落在 stance（妈妈爽快认错 vs 钟离坦言考虑不周）与 omit，stance 重合仅 0.03。此项列入人工复核，**不作为可辨识性已提高的证据**。其余 29 条同情况跨角色 focus／stance／omit 字面重合均 <0.5。

> 自动相似度只能发现字面撞车，不能证明语义自然度或隐藏角色名后的真人辨认率。本轮不声称辨识度已提高。

## 5. 未解决项

- 本表尚未接入运行时，`enrich` 仍读旧 `cognition`／`communication` 字段；规则表与现有字段的**取舍与去重**需 Codex 决定（见 §6），否则可能叠加重复指令。
- `self_minimization` 情况在第五轮 dev-cases 六场景中没有对应题，probe 未覆盖该情况；其预期仅在 `contrasts.md` 与规则表中以创作示例体现，需后续补题实测。
- probe 的 space／distance 预期、以及全部 focus／must_avoid／reason 均为**编辑判断**，不是模型输出；distance 的 focus 是边界 turn 下的最小注意，非五种认知情况。
- 字面重合阈值（0.5）与 bigram 相似度是粗筛，可能漏掉语义相近但用词不同的撞车，也可能把有意收敛误报；需人工复核与真人盲评。
- 未运行会触及数据库的后端测试，未做固定模型实聊，未做真人盲评；30 张卡其余 24 个角色不在本任务范围。

## 6. 给 Codex 的接入建议

1. **选一条，不整卡注入**：在 `enrich` 或其后，按当前 behavior／情境与用户原话证据，从 `profiles.json` 命中**一条**规则，只取 focus／stance／omit 作表达提示；`if_absent` 用于证据不足时收敛。建议以独立开关灰度，缺省回退现有 `cognition` 字段。
2. **与现有字段去重**：本表 focus 与 `cognition.first_attention`／`emotion_reading` 语义重叠。接入时二选一或合并，避免同一指令多层叠加（第五轮 conflicts 已提示「回应新细节」类指令叠加会诱导数字／时长复述）。优先小改，不要同时加多层禁令。
3. **不碰权限与动作**：规则表不含动作与权限，接入时不得据此放宽 `allow_advice`／`allow_question` 或改变 `choose_move`。correction 永远以用户纠正后的事实为准。
4. **保留缺省收敛**：证据不足、用户要安静／别分析／保持距离时，走 `if_absent` 与现有 quiet／user_distance 策略，允许普通闲聊和沉默，不为差异硬套镜头。
5. **验收顺序**：先固定模型、隐藏角色名，复测本表四对角色（小窝×雏田、柚子×小窝、妈妈×姐姐、钟离×姐姐）与 mixed／good_news／repair 三组对照，记录 `reply_source`、`role_move` 与最终回复；再开展真人匿名盲评。补 `self_minimization` 实测题。**不以自动相似度或创作样例代替真人结果。**
6. **合并前备份**：若后续把规则表并入正式卡或 `personas.md`，先备份当时最新正式六卡并刷新加载缓存，不得直接覆盖已发生并行修改的新版本。

## 7. 复现与回退

```powershell
# 完整离线校验（纯标准库，不触数据库/网络/模型）
backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round6\A\verify.py
```

回退：本表未部署，无需回退生产。删除 `docs/teleagent-round6/A/` 即可移除本轮交付；工作区其他会话的未提交改动不受影响。

> AI生成