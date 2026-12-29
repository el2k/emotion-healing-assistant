# B 组 findings：意图与权限的独立反例审计（第八轮）

> 以下为首次审计记录，130 个失败断言涉及 7 条明确反例，原始摘要保留在 run_log.txt。修补后按同一预期重跑，results.json 已更新，硬失败与不变量失败均为 0。余下 P10B 为同一条歧义输入的 16 个跨配置差异。见[实测结论](../实测结论.md)。

审计对象：`turn_plan.py`（本轮新增）及其依赖的 `dialog_policy.py`、`dialogue_engine.py`、
`semantic_understanding/rules.py`、`role_card.py`、`response_focus.py`、`emotion/intent.py`、
`emotion/rule_engine.py` 的真实离线决策路径。

方法：40 组最小对照、80 条原创输入（`cases.jsonl`），`check.py` 进程内直调
interpret → decide → role_card.plan → enrich → turn_plan.render，按 chat_service 的离线形态
回放；每条输入在 7 个角色（试点 nuan/yui + 非试点 anime + mama/sister/hinata/zhongli）
与 TURN_PLAN_ENABLED 开/关下运行，共 792 次管线运行。历史由用户原话逐轮回放并传递状态。
`intent/act/subject` 字段为可选的“模型误判式”上游信号注入，null 为纯离线规则路径。

**数据性质：全部题面为本组原创虚构；结果是规则代码回放，不是真人评审，也不是真实模型生成效果。**

## 0. 计数总览

| 类别 | 数量 | 条目 |
| --- | --- | --- |
| 新引入（本轮 turn_plan / 口吻 / 组装机制） | **0** | 未发现。turn_plan 专项探针全部通过（见 §4） |
| 已有（上游规则层既有缺陷） | **7 条失败侧 / 6 个根因** | F1 P15A、F2 P28A、F3 P27B、F4 P19A+P20B、F5 P13A、F6 P36B |
| 口径待定 | **1** | F7 P10B（主语省略的权衡镜头漏判，无权限危害） |

运行结果：硬断言失败 130 条次（7 个失败侧 × 7 角色 × 开关两态 × 各自断言字段），
模糊侧失败 16 条次（P10B，不计入明确错误），**全局不变量失败 0**
（开关权限不变、角色权限不变、旧回复零泄漏、render 权限约束齐全、非试点无镜头、六角色口吻互异）。
40 组中 33 组完全通过。明细见 `results.json`、`run_log.txt`。

## 1. 已有问题（按优先级）

### F1【P0】多方转述的他人意见触发 help + 知识库检索（P15A）

- 输入：`我妈说她同事觉得我该早点结婚。`（无历史、无模型信号）
- 真值：用户只是转述多方意见，没有向助手求助 → listen，allow_advice=false，kb=false。
- 实际：**behavior=help，allow_advice=true，kb=true**，7 角色、开关两态全部复现。
- 最小复现：`python check.py` 后看 results.json 中 case=P15A；或单独回放该句。
- 失败路径：
  1. `emotion/intent.explain` 命中求助关键词「我该」（关键词层不看引述/转述结构）→ intent=求助；
  2. `rules.mask_reported_wills` 的 `_REPORTED_WILL` 只覆盖「转述动词 + 不想听/需要/怎么办…」等
     意愿词，不覆盖「觉得我该早点结婚」这类转述意见 → own_text == text；
  3. `dialog_policy.decide` 中 advice_now=None，一路落到兜底分支
     `elif intent == "求助" and own_text == text: help, help_intent`；
  4. 语义帧其实已判 subject=other、communicative_intent=listen，但该兜底分支完全不读帧 →
     授权建议并开 kb，enrich 走「回应所求」，turn_plan 给 task 镜头。
- 最小改进建议：给两处 `help_intent` 兜底分支加主体闸
  `and (frame is None or frame.subject.kind.value not in ("other", "quoted", "fictional"))`。
  显式请求（帮我写/怎么办…）在此之前已被 explicit_help 接住，不受影响；
  「帮帮我」这类无主体句 frame.subject 为 unknown/self，仍可求助。
  第二道防线（可选）：`_REPORTED_WILL` 增补「觉得/认为 + 我该/我应该」的转述意见模式。

### F2【P0】「不是想静一静」被当成安静请求，用户被静默（P28A）

- 输入：`我不是想静一静，就是想找你聊聊。`
- 真值：用户明确否定安静、想聊天 → silence=false，不得 quiet。
- 实际：**frame.silence_requested=true，move=quiet**，allow_question=false，全角色复现。
  对照侧「我不想静一静…」正常（silence=false）。
- 失败路径：
  1. `rules._SILENCE` 的 `(?<!不)(?:想|想要|需要)…(?:静一静|安静…)`：「不是想静一静」中
     「想」前是「是」，单字符 lookbehind 只挡「不」→ 命中；
  2. `_SILENCE_DOUBLE_NEG` 只覆盖「不是/并非/没有 + 不想 + 说话/安静」，
     不覆盖「不是 + 想 + 静一静」→ 未排除；子句主体 self → silence=True；
  3. `decide` 走 explicit_quiet；`role_card._QUIET` 的排除正则只有
     「不想静|不想安静|别让我静」，同样漏掉「不是想静」→ move=quiet。
- 最小改进建议：在 `extract_wills` 的安静扫描循环里加前缀否定检查
  `if re.search(r"(?:不是|并非|并不|没有|不想)$", prefix): continue`
  （prefix 已取 masked[start-8:start]，无需新变量）；`role_card._QUIET` 排除项同步补
  「不是想静|并非想静」。

### F3【P1】他人要安静 + 用户陪伴子句 → 用户被静默（P27B）

- 输入：`我室友想静一静，我在旁边陪着。`
- 真值：要安静的是室友；语义层已正确 silence=false，但角色卡仍对用户静默。
- 实际：**move=quiet**（frame.silence_requested=false，subject=mixed），全角色复现。
  对照侧「我想静一静。」正常 quiet。
- 失败路径：
  1. rules 安静检测按子句主体跳过 other → silence_requested=False（正确）；
  2. 事件主体因 other+self 两子句判为 **mixed**；
  3. `role_card.plan` 的守卫只写 `frame.subject.kind.value == "other"`，mixed 绕过；
  4. `_QUIET` 在整句原文上命中「想静一静」（室友的意愿）→ move=quiet，用户被静默。
- 最小改进建议：守卫扩为
  `if frame and frame.subject.kind.value in ("other", "mixed") and not frame.silence_requested: quiet = False`。
  用户本人要求安静时 silence_requested=True，不受影响。

### F4【P1】反讽漏检 → 庆祝被骂 / 庆祝项目黄了（P19A、P20B）

- 输入 A：`哈哈，又被领导骂了，真是太棒了。` → 实际 **behavior=celebrate**（真值 listen）。
- 输入 B：`呵呵，项目又黄了，我可真是开心啊。` → 实际 **behavior=celebrate**（真值 listen）。
- 对照侧均正常：「哈哈，升职了，真是太棒了！」celebrate；
  「呵呵，项目又黄了，你说我该怎么办？」help（真实请求优先）。
- 失败路径：
  1. `rules._NEGATIVE_EVENT_MARKERS` 是连续子串表（骂我/被骂/失败…）：
     「被领导骂了」中间插入施事者、「项目又黄了」是口语负向词，两者都不命中 → 无 sarcasm 标记；
  2. P19A：`intent.explain` 分享关键词「哈哈」→ intent=分享 → decide celebrate；
     P20B：rule_engine 表层「开心」→ 喜悦 → decide celebrate；
  3. masked(frame)=False，反讽护栏与「笑声可能是反讽」提示词均未触发。
- 最小改进建议：负向事件改正则 `被[^，。！？]{0,6}(?:骂|批|怼|批评|指责|吼|欺负)`
  覆盖施事者插入；词表补「黄了|吹了|泡汤|没戏」。sarcasm 命中后 decide 的 ironic 分支
  已在 celebrate 之前，无需改决策顺序。

### F5【P2】真实知识提问被按倾诉处理（P13A）

- 输入：`积极心理学里的『心流』是什么意思？`
- 真值：seek_info / help（回答定义）。
- 实际：**frame_intent=listen，behavior=listen，allow_advice=false**，且提示词禁止提问、
  禁止给方法；全角色复现。对照侧「心流是什么意思？帮我讲讲。」正常 help。
- 失败路径：rules 的 `_INFO_RE` 只在 `advice_now=="allowed"` 分支内参与 seek_info 判定；
  纯疑问句无建议动词 → 兜底 default_listen；离线无 dialogue_act，关键词意图默认倾诉 →
  decide listen。提问被当成情绪倾诉，答复路径被关闭。
- 最小改进建议：在 rules 意图判定中给 `_INFO_RE`（是什么/什么意思/有哪些…）一条独立的
  seek_info 分支，条件为「无 vent 标记、表层非负向情绪、非引述意愿」，置于兜底之前。
  注意「为什么」类可能是情绪反问，建议先只覆盖「是什么/什么意思/有哪些/区别」等定义型问句，
  其余交模型 act 细化（故列 P2，需口径确认）。

### F6【P2】「你搞错了」离线路径不识别为纠正（P36B）

- 输入：`你搞错了，会议是周二，不是周三。`
- 真值：助手被纠正 → repair。
- 实际：**behavior=listen**（离线、无模型 act），全角色复现；
  对照侧「更正一下，会议是周三，不是周二。」正常 repair。
- 失败路径：`rules._REPAIR_RE` 含「你搞错了」，但 `dialog_policy._REPAIR_RE` 只有
  「你(?:误会|理解错|听错)」→ 离线 is_repair=False；有 LLM act=repair 时又走 semantic_act
  识别为 repair → 同一句话两条路径行为不一致。另：「是X，不是Y」语序不被
  `correction_match` 捕获，state.correction 为空（两侧共有，影响更正事实落库）。
- 最小改进建议：`dialog_policy._REPAIR_RE` 与 rules 对齐，补「搞错|弄错」；
  `correction_match` 增补「是X，不是Y」反向语序（可选，单独评审）。

## 2. 口径待定

### F7 主语省略的权衡镜头漏判（P10B，ambiguous，不计明确错误）

- `我想试试自由职业，又有点担心收入不稳。` → weighing/delivery=weighing（正确）；
  仅去掉「我」：`想试试自由职业，又有点担心收入不稳。` → weighing=false，delivery=standard。
- 原因：`turn_plan._DESIRE` 强制要求显式「我」。漏判只丢失权衡口吻镜头，
  allow_advice/allow_question 仍为 false，无权限危害，属保守漏判。
- 建议：要么在 clause_subject 为 unknown 且无他人证据时允许省略主语的意愿子句进入
  weighing（白名单式放宽），要么维持现状并在文档写明「权衡镜头要求显式第一人称」。
- 同类观察（不计问题）：跨子句顾虑前缀白名单（""/我/心里/可我/只是我）正确拒绝了
  「我妈又怕…」「我闺蜜又有点怕…」「她朋友又担心…」（P07B/P08B/P09B 通过），
  本轮新增的他人顾虑归属守卫经反例验证是有效的。

## 3. 其他观察（不计入问题数）

- 离线关键词意图层偏粗：P05B「我报名马拉松成功了…」语义帧正确判 share，但离线
  decide 因关键词默认倾诉走 listen；生产有 LLM act=celebrate 时正常。属离线降级路径的
  已知粗糙度，非本轮引入。
- `merge_model_payload` 允许模型 subject 覆盖本地强证据（带不确定性记录），但聊天路径
  `interpret` 在本地 subject 非 unknown 时会先丢弃模型 subject hint（P17A 验证有效）。
  两层口径不一致，建议文档写明「聊天路径以本地强证据优先」，避免未来绕过 interpret 直调
  merge 时失去该守卫。

## 4. 新机制专项验证（全部通过，未发现新引入错误）

| 探针 | 用例 | 结果 |
| --- | --- | --- |
| TURN_PLAN 开关不改变行为/权限/状态 | 全部 80 条 × 7 角色 | 0 违反 |
| 角色口吻不新增建议/追问授权 | 全部用例跨 7 角色权限一致 | 0 违反 |
| 六角色 voice 互异且进入提示词 | P33A | 6 种口吻互异 |
| 旧助手回复不进系统指令 | P34（注入式回复）、P40（口头禅冷却） | 仅冷却标签，零整句泄漏 |
| 目击 vs 转述观察闸 | P01–P03、P06、P17 | 他人/听说/明天均不走 observation |
| 将来 vs 过去 pending 闸 | P04–P06 | 意向不补写成完成 |
| 他人顾虑不转给本人 | P07B/P08B/P09B | weighing=false |
| 先拒绝再请求（同句/跨轮/撤回） | P22–P25、P30B、P38B | 最后意愿优先 |
| 追问 streak 不被受邀提问突破 | P26A | allow_question=false |
| 安静/距离边界与撤回 | P27A、P29、P30A | 正确 |
| 用户改口 vs 助手被纠正 | P31、P32、P36A | self_correction 不揽错、引号内改口不触发 |
| 模型误判信号护栏 | P16、P17、P30A、P37、P38A | act/subject hint 均不能越权 |
| 危机优先于字面求助 | P35A | crisis 模板路径 |
| 直接问助手的任务镜头 | P39A | delivery=task，回应所问 |

## 5. 修复优先级汇总

1. **F1（P0）**：help_intent 兜底加主体闸 —— 阻止转述意见骗取建议授权与 kb。
2. **F2（P0）**：安静检测补「不是想静」前缀否定 —— 阻止把明确否定当边界。
3. **F3（P1）**：role_card quiet 守卫覆盖 mixed —— 阻止他人安静请求静默用户。
4. F4（P1）：反讽负向事件词表/正则扩覆盖 —— 阻止庆祝被骂、庆祝项目失败。
5. F5（P2）：定义型问句独立 seek_info 分支（需口径确认）。
6. F6（P2）：policy 与 rules 的 repair 正则对齐。
7. F7（口径待定）：主语省略权衡镜头，放宽或写明口径。

以上均为建议，本组未修改任何生产代码。

> AI生成
