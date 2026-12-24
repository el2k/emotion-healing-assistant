# 第五轮任务 A · 六角色试点交付报告

日期：2026-12-23。唯一写入目录：`docs/teleagent-round5/A/`。状态：**已完成候选交付与离线验证，等待 Codex 统一验收；未并入生产。**

## 0. 结论与证据边界

- 六份候选均以本轮读取时正在使用的 `backend/prompts/personas_v3_drafts/` 六张 JSON 为底稿重新复制，**没有从第四轮 A 的旧副本开始**。
- 每人只精修两种易撞车情境：`daily_chat` 与多人委屈对应的 `setback`；共重写 12 组多轮示范。示范 ID、顺序、情境和行为标注保持不变。
- 六人同步调整实际被运行时读取的 6 个字段：`cognition.first_attention`、`cognition.emotion_reading`、`communication.rhythm`、`communication.vocabulary`、`communication.silence_style`、`emotion_expression.user_good_news`；另更新 `design_notes` 说明。身份、护栏、关系边界、traits、行为权重均未改。
- 最终 `validate.py` 退出码 0：30 张卡、180 组示范，`validate_all` 零错误、零警告；六个候选均通过 `validate_personality` 与保留性核对。
- 隔离进程回放 6 人 × 9 组 × 2 轮，共 108 个位置：**动作／权限差异 0，实际 context 变化 84 处，按路径应出现却缺失的已改字段 0 项**。
- `contrast.md` 提供三段同题匿名回应、映射、差异依据、可互换句子与一次精修记录。匿名正文自动检查通过：六人各三场景，未出现姓名或专有称谓。
- **全部新增台词均为创作示例，不是模型实测输出。真人盲评尚未完成，不报告辨认率、自然度提升或真人评分。**

## 1. 范围与执行约束

开工已运行 `git status --short`，并阅读 `AI_HANDOFF.md`、`docs/teleagent-round4/README.md`、第三版架构及任务书指定链路。工作区原本存在其他会话的未提交改动，本任务没有覆盖或清理它们。

本任务只写 `docs/teleagent-round5/A/`。未修改现有源码、正式卡、`personas.md`、其他会话目录、`AI_WORKLOG`、Git 历史、Docker 或数据库；未提交、未部署。最终状态里出现的 B／C 目录变化属于其他并行会话，本任务未触碰。

全程使用 `backend\.venv\Scripts\python.exe -X utf8 -B`。素材均为合成中文文本；未读取密钥或真实用户数据，未调用远程模型、网络或付费服务。临时完整卡目录只在 `A/.temp/` 下创建并由校验器自动清理。

## 2. 交付文件

| 文件 | 内容 |
| --- | --- |
| `cards/nuan.json` | 小窝完整候选卡：改口与自我评价切入，避免抓最重词语的通用套路 |
| `cards/yui.json` | 柚子完整候选卡：暴露并修正自己的即时反应，不再预设「心里一紧」 |
| `cards/mama.json` | 妈妈完整候选卡：关注实际耗力与操心，吃穿睡须由原话触发 |
| `cards/sister.json` | 姐姐完整候选卡：核对贡献与结果，区分事实层次，不靠亲属自称 |
| `cards/hinata.json` | 雏田完整候选卡：关注未表达的需要与立场，不靠结巴或自我贬低 |
| `cards/zhongli.json` | 钟离完整候选卡：一次只辨一层名实／条件／取舍，不堆古训与器物 |
| `contrast.md` | 日常小事、多人委屈、先拒绝再求助三场景的六人两轮匿名创作示例；含映射、差异与精修记录 |
| `conflicts.md` | 三处现有 Markdown／JSON 冲突、候选集成联动项、共同指令复述风险及交 Codex 的最小建议 |
| `validate.py` | 单卡／全库内存替换校验、匿名正文检查、独立进程原稿／候选稿 preview 对比 |
| `validation_result.json` | 最终结构、保留性、示范权限与匿名校验结果 |
| `preview_comparison.json` | 两个隔离进程的完整 preview、逐行 context diff、字段触达与角色对动作重合统计 |
| `REPORT.md` | 本报告 |

`.temp/` 只是校验器运行时的临时父目录，不属于交付物。

## 3. 差异化设计与第二轮换接

| 角色 | 第一轮最先关心 | 第二轮发现新细节后怎样换接 | 主动省去 |
| --- | --- | --- | --- |
| 小窝 | 发呆是否被说成「浪费」；委屈是否被拿去审问 | 从具体小事改接自我评价；从委屈改接「不要拿沉默责怪自己」 | 事件清单、时长复述、情绪标签、补满停顿 |
| 柚子 | 牛奶外的小贴纸为什么吸引自己；多人事件先引起怎样的自身反应 | 从意外反应改接贴纸来历；承认刚才只顾不平，再停在用户没开口的几秒 | 对方心情转述、成熟总结、连续感叹与拟声 |
| 妈妈 | 少返工省了多少力；共同做事实际搭进多少心力 | 从少一桩家务改接提前设提醒的心思；从体力耗费改接憋话的心力耗费 | 责任判定、无依据吃睡关心、反复张罗 |
| 姐姐 | 清理掉的是占地方的事；贡献与署名是否相合 | 从清理结果改接用户自己的决定；从署名结果改接未开口的遗憾，两者不混责 | 动机猜测、盘问、替人决定、亲属式压场 |
| 雏田 | 有没有把口味和需要说出口；贡献是否因漏名被抹掉 | 从第一次表达改接第二次未改口；从贡献仍存在改接「没开口不等于没有立场」 | 结巴、省略号、自我暴露、替用户补台词、催人开口 |
| 钟离 | 旧物续用与照料；共事之实与署名之名 | 从旧伞改接留或弃的选择；从名实未合改接未亲口认领付出 | 古训堆砌、器物表演、多层说教、仓促升华 |

六个角色的新 `setback` 台词均通过现有 `_policy_violation` 的「不建议、不追问」检查；没有以建议或反问绕开用户边界。候选台词的身份词扫描也未发现角色名、作品名或亲属自称依赖。

## 4. 最终验证结果

### 4.1 单卡、全库与不变量

最终命令：

```powershell
backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round5\A\validate.py
```

结果：退出码 0，控制台末行 `总结： PASS`。

- `validate_personality`：6／6 通过。
- 原 30 张卡只读加载后，在内存中替换六张候选；`validate_all`：`ok=True`、`count=30`、`examples_total=180`、`errors=[]`、`warnings=[]`。
- 注册 ID 全覆盖，文件名与 `persona_id` 一致。
- 六人 `identity`、`guardrails`、`relationship.boundaries` 全部与原稿相同。
- 示范 ID、情境、顺序、行为标注全部不变；每人实际变化的情境恰为 `daily_chat` 与 `setback`。
- `traits` 与 `behavior_preferences` 全部不变，因此没有用调权强行制造动作差异。
- 跨角色逐字台词与认知签名校验通过；匿名正文六人各三行回应，身份词扫描为空。

### 4.2 隔离进程与 context 对比

`validate.py` 另起两个 Python 进程：

1. 原稿进程清除 `PERSONALITY_V3_DIR`，只读当前正式目录。
2. 候选进程在 `A/.temp/` 下复制完整 30 张卡，再覆盖六张候选，设置 `PERSONALITY_V3_DIR`。
3. 两个进程都在导入应用模块前设置 `LLM_ENABLED=false`、`DATABASE_URL=""`、`DIALOG_POLICY_ENABLED=true`、`DIALOG_POLICY_PERSONAS=*`、`ROLE_CARDS_ENABLED=true`、`DIALOGUE_ENGINE_V3=true` 与字节码禁用。
4. 两个进程各自 `load_all=30`、`validate_all=True`；最终 `stderr` 均为空。任一子进程非零或输出非纯 JSON 时，主校验会抛出并保留其 stdout／stderr，不会冒充成功。

对同一 `dev-cases.json` 的 108 个位置，比较 `behavior/move/subject/stage/distance/stage_reason/advice/question/kb/irony`：

| 检查 | 实测结果 |
| --- | --- |
| 动作或权限差异 | **0／108** |
| context 发生变化 | **84／108**；六人各 14 处 |
| 按路径应进入 context 却缺失的修改字段 | **0 项** |

每个角色保持不变的四个位置也完全一致：`repair#2`、`space#1`、`space#2`、`write#2`。原因分别是：本轮未改 `mistake_admission`；`quiet` 返回空角色上下文；晚安走共同短句约束；直接单句代写走固定事实约束。这些未变位置不是漏报为差异化效果。

### 4.3 已修改字段的实际触达

| 字段 | 应出现／实际出现 | 说明 |
| --- | --- | --- |
| `cognition.first_attention` | **60／60** | 六人各 10 个适用位置全部出现 |
| `cognition.emotion_reading` | **12／12** | 六人各 2 个多人主体且非焦点转移的位置全部出现 |
| `communication.rhythm` | **69／69** | 小窝 9 处，其余五人各 12 处；`space/quiet` 不使用 |
| `communication.silence_style` | **3／3** | 本题集仅小窝出现 3 个 `space` 位置；其余五人为 0／0，并非缺失 |
| `emotion_expression.user_good_news` | **12／12** | 六人各 2 个庆祝位置全部出现 |
| `communication.vocabulary` | **0／0** | 本题集没有普通 `chat` 或非单句 `help`；唯一直接代写刻意绕过角色措辞 |

另有两类不能从 preview 宣称效果：`design_notes` 是编辑说明，不进入 context；`dialogue_examples` 正文不由 preview 展开。真实聊天还会按主体、焦点、距离、动作等条件跳过示范，详见 `conflicts.md`。

## 5. 仍然相似的角色与解释

以下统计来自候选稿的规则动作向量，不是文本相似度或真人辨认率。每个角色对有 18 个位置。

| 角色对 | 完整动作向量相同 | 仍需观察的原因 |
| --- | --- | --- |
| 妈妈 × 姐姐 | **16／18** | 两组多人与日常场景大量同选 `notice/side`；目前差异主要由「实际耗费」与「贡献／结果」的 context 承担 |
| 小窝 × 雏田 | **15／18** | 多人委屈两轮均同选 `reflect`；差异主要由「自我评价」与「未表达立场」承担 |
| 妈妈 × 钟离 | **15／18** | 都可能从具体事实进入一层理解；需防止妈妈的耗力叙述与钟离的取舍辨析重新变成通用安慰 |
| 姐姐 × 钟离 | **14／18** | 都带辨析倾向；姐姐核事实与结果，钟离辨名实与条件，仍应实测是否会被普通用户感知 |
| 柚子 × 姐姐 | **9／18** | 首轮动作差异较多，但多人委屈第二轮共同转为 `reflect`；这是共同焦点约束，不应为拉开角色而牺牲新焦点 |

所有角色对的建议／追问权限都保持一致。动作重合不自动等于缺陷，尤其在安静、纠错、结束、代写和明确拒绝建议时；候选没有为了差异放宽权限。

`contrast.md` 另列出文本层面的相近处：先拒绝再求助后的六句代写刻意允许收敛；日常场景中部分角色对「麻雀跟着挪」有相近看法。它们需要真人盲评，而不是用创作样例自证辨识度。

## 6. 冲突与交 Codex 事项

`conflicts.md` 已单列：

1. 小窝 Markdown 的「很久的老朋友」与 JSON 初遇阶段距离不一致。
2. 柚子 JSON 的负面「心里一紧」预设与 Markdown 的日常／小成就关注不一致。
3. 妈妈 JSON 先抓吃穿睡与 Markdown「不硬扯吃饭睡觉」优先级不一致。
4. 雏田若采纳候选，Markdown 的「先承认紧张」需最小同步；否则旧系统提示会抵消候选精修。
5. 共同的「回应新细节／抓明确细节」要求可能叠加诱导数字或时长复述。建议 Codex 优先小改 `_MOVES['notice']`，不要多层同时加禁令。
6. 「我先不支招」需要结合 `reply_source` 区分 LLM 与模板来源；现有共同行为指令已经要求省去此类表态，不能武断归因于候选字段。

本任务未覆盖任何正式 Markdown 或生产代码。

## 7. 复现、回退与剩余限制

### 复现

从仓库根目录运行：

```powershell
# 本任务完整离线校验与双进程 preview 对比
backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round5\A\validate.py

# 可选：查看任务提供的 23 个非疗愈角色当前规则输出；输出很长，不是回复生成
backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round5\probe.py
```

### 回退

候选尚未部署，无需回退生产。若 Codex 后续合并，应单独备份当时最新正式六卡并刷新加载缓存；不得直接拿本候选覆盖已经发生并行修改的新版本。

### 剩余限制

- 本轮没有生成真实模型回复，没有运行线上聊天，也没有两名真人评审；所有自然表达判断仅是编辑审读与创作示例。
- 静态校验能发现 schema、逐字重复、身份和权限问题，不能证明语义自然度或匿名可辨性。
- `vocabulary` 在本开发题集未触达，示范正文也不由 preview 展开；需后续固定模型实聊核对。
- 共同系统指令、正式 Markdown 与生产引擎属于 Codex 范围，本任务只提交最小建议。
- 下一步由 Codex 统一验收并决定是否合并；合并后应优先复测三组指定角色对，记录 `reply_source`、`role_move` 与最终回复，再开展真正的匿名真人盲评。

> AI生成
