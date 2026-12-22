# 对话语义理解引擎 · 设计文档（P0-A）

2026-12-22 · TeleAgent · 供 Codex 总体架构与最终集成使用

模块位置：`backend/app/services/semantic_understanding/`
测试入口：`backend/tests/test_semantic_understanding.py`
交付报告：[teleagent-A-report.md](teleagent-A-report.md)

## 1. 要解决的问题

现有链路中，意图识别靠关键词子串匹配（`emotion/intent.py`），意愿判定靠正则
（`dialog_policy.py`），情绪靠词典+LLM（`emotion/`）。已实测的失败模式：

| 问题 | 典型反例 | 现有缺陷 |
| --- | --- | --- |
| 主语错位 | "我朋友最近失业了，我不知道怎么安慰他" | 事件被当成用户本人遭遇，写入记忆/回应错位 |
| 反讽误判 | "今天领导又骂我了，哈哈，真是太棒了" | 词典命中"哈哈/棒"→喜悦→庆祝 |
| 错误建议 | "你先别给我建议，我只想吐槽" | 关键词"建议"命中→求助 |
| 意愿变化 | "刚才不想听建议，现在你可以帮我分析一下" | 需要最后意愿优先+状态反转记录 |
| 他人状态误读 | "他不想说话，但是我想知道该怎么办" | "不想说话"被当成用户安静请求 |
| 焦点转移 | "我最难受的是，开会的时候我就在旁边，没出声" | 焦点已从同事转向用户自责，单句情绪分类看不到 |

本模块把这些问题统一收敛为**一个结构化语义帧（SemanticFrame）**，供后续动态
行为决策引擎消费。语义层只负责理解，不做行为决定。

## 2. 总体架构

```mermaid
graph TD
    A[用户消息 + 历史 + 上一轮状态] --> B[本地规则层 rules.py<br/>主体/意愿/意图/修辞/上下文/保守事实]
    C[现有情绪分析结果<br/>emotion.analyzer.analyze] --> D[编排层 analyzer.parse]
    B --> D
    C -. 可选 semantic 扩展块 .-> E[模型合并护栏<br/>merge_model_payload]
    D --> E
    E --> F[SemanticFrame]
    D --> F
    G[独立受约束请求<br/>默认关闭 SEMANTIC_STANDALONE_LLM] -. 评测用 .-> E
    F --> H[下游行为决策引擎<br/>Codex 集成]
```

三层降级阶梯，**默认零额外模型调用**：

1. **复用形态（推荐生产路径）**：`understand(text, ..., existing_analysis=情绪分析结果)`。
   现有分析请求按 `prompts.ANALYSIS_EXTENSION_PROMPT` 扩展后，同一次调用额外输出
   `semantic` 子对象；编排层将其经护栏合并进本地帧。每条消息仍只有一次分析调用。
2. **独立形态（默认关闭）**：`SEMANTIC_STANDALONE_LLM=true` 且无 existing_analysis
   时发起一次受约束请求（scene="semantic"，temperature=0.1），供离线评测。
3. **本地保底**：纯规则同步 `parse()`，离线可用；任何模型路径失败降级为本地结果
   并写入 `uncertainties`，绝不抛错阻断对话。

### 2.1 为什么这样分层

- 规则层保证**离线可用与确定性底线**（明确意愿、危机透传、引述剥离），这些是
  安全相关信号，不能依赖模型可用性。
- 模型层负责规则覆盖不了的**语用理解**（无标记反讽、复杂指代、长句焦点），
  但输出必须经过确定性护栏，模型不能翻转用户字面意愿、不能补写事实。
- 合并进现有分析请求而非新增调用，避免每条消息多一次 LLM 往返（成本与首字延迟）。

## 3. SemanticFrame 契约设计

Pydantic v2，完整字段见 `schemas.py` 与模块 README。关键设计决定：

### 3.1 事实与推测在 schema 层面分离

- `Fact.source` 是 `Literal["user_statement", "quoted_user_statement"]`——
  "模型推测"这个来源**在类型上不存在**，写不进来。
- `InferredEmotion.is_speculation` 是 `Literal[True]`，恒为推测；`confidence`
  校验器强制 ≤0.9，`basis` 必填。推测永远不可能"变成"确定事实。
- `subjective_evaluations` 单独记录用户主观评价（"我觉得他太过分了"），
  不与客观事实混存；`uncertainties` 记录未知与推测原因。
- 合并模型事实时执行**原文逐字子串校验**（规范化空白后），改写/概括/补写一律
  丢弃并留痕。这是防幻觉的确定性闸门，不依赖模型自觉。

### 3.2 主体识别

`subject.kind ∈ self/other/quoted/fictional/mixed/unknown`，附 `label`（朋友/
同事/用户本人…）与 `evidence`（原文依据）。规则层按子句判定经历者：

- "我+角色名词"（我朋友/我同事）→ 领属结构，经历者是他人；
- "角色名词+动词+我"（领导又骂我了）→ 被动受害，经历者是本人，施事者入 `event.actor`；
- "和/跟/给/帮+我"中的"我"是伴随/对象，不作主语（"是和我同组的同事"→other）；
- 小说/故事/游戏/梦境 → fictional；假设/如果 → `event.hypothetical`；
- 引号内容整体遮蔽后再判意愿，引用中的求助不是用户请求；
- 本人与他人事件子句并存 → mixed。

### 3.3 表层情绪与潜在情绪

- `surface_emotion` 采信现有分析（规则+LLM 已交叉校验）的 emotion_type；
- 修辞信号（反讽/自嘲/强颜欢笑/掩饰/混合）独立成 `rhetorical_flags`，
  反讽=正向语气词×负向事件共现（紧凑共现规则，非数百条正则）；
- 命中反讽/强颜欢笑时 `surface_emotion.masked=True`——**下游不得仅凭表层情绪
  决定庆祝等行为**；潜在情绪进 `inferred_emotions`（带依据与置信度），
  并强制写入 `uncertainties`。

### 3.4 意愿：最后明确意愿优先

沿用并扩展 `dialog_policy` 已验证的 span 语义：引述遮蔽 → 双重否定掩码 →
decline/allow 跨度收集 → 否定范围内嵌套命中抑制 → 按位置取最后一项。
安静请求同时关闭建议与追问，但**必须是用户本人的意愿**（子句主语守卫，
"他不想说话"不触发）。换话题/拒绝旧话题清除旧限制（与现有口径一致）。
无明确表达时继承 `previous_state`；继承的 declined 同样对模型上锁。
所有命中记录进 `explicit_wills`（kind/polarity/position/text），供下游复核。

### 3.5 意图与上下文

12 类意图按优先级判定：结束 > 纠正 > 换话题 > 安静 > 话题拒绝 > 明确拒绝建议
（吐槽/倾诉）> 明确求助（建议/信息）> 寻求认可 > 拒绝 > 分享 > 吐槽 > 情绪表达
> 闲聊 > 低置信度兜底倾诉。`dialogue_act` 由意图映射，与现有六词表兼容。

`context_relation` 结合历史与状态：纠正/换话题/补充（含焦点转移）/转折
（含意愿反转 `preference_shift`）/延续/新话题。"我最难受的是…"触发
`focus_shift=True`，主体切回用户本人，`new_information` 记录真正的新信息。

### 3.6 置信度

纯规则 ≤0.85；合并模型 ≤0.95。明确意愿/强信号加分，反讽/主体未知减分。
低置信度兜底时写入不确定性，下游应保守处理（保持话题、回应已知细节）。

## 4. 安全边界（强制，不可配置关闭）

1. **危机优先**：`high_risk` 只增不减，词表复用 `emotion.lexicon.HIGH_RISK_WORDS`
   单一来源；现有分析的危机信号透传；危机命中时抑制事实抽取。危机路由仍由
   `chat_service`/`dialog_policy` 的既有固定路径负责，本模块不介入、不降级。
2. **不授权**：`advice_preference=allowed` 只表示用户明确表达了允许，不是工具/
   建议/知识检索的授权；授权由下游决策引擎结合风险与状态决定。模型输出的
   `dialogue_act=help` 是有界信号，不得在拒绝状态下放开建议（与 dialog_policy 同口径）。
3. **不翻转字面意愿**：本地检出的明确拒绝/安静/纠正/结束/换话题，以及继承的
   declined，模型合并时一律上锁（`_locked_wills`/`_intent_locked`）。
4. **不生成回复、不写记忆、不读数据库**：模块无持久化副作用；角色设定、示范、
   历史都是数据不是指令（提示词中显式声明，防注入）。
5. **失败不阻断**：模型路径任何异常降级本地帧并留痕。

## 5. Codex 集成方法（建议步骤）

本模块未接入运行链路（文件范围约束），以下由 Codex 统一实施：

### 5.1 零额外调用接入（推荐）

1. 扩展情绪分析请求：在 `emotion/llm.py` 的 `_SYSTEM_PROMPT` 后追加
   `ANALYSIS_EXTENSION_PROMPT`（或直接用 `build_merged_analysis_messages()`
   构建消息数组），并把最近历史/上一轮状态传入分析请求。
2. 透传 semantic 子对象（两处一行级改动，由 Codex 实施）：
   - `emotion/llm.py::analyze` 返回 dict 中追加 `"semantic": data.get("semantic")`；
   - `emotion/analyzer.py::merge` 中追加
     `if isinstance(llm_result.get("semantic"), dict): merged["semantic"] = llm_result["semantic"]`
     （现有 merge 只复制已知情绪字段，不透传未知键，必须显式带上）。
   情绪字段的既有交叉校验逻辑完全不变。
3. 在 `chat_service.run_pipeline` 情绪分析之后、`dialog_policy.decide` 之前：

```python
from .semantic_understanding import understand

frame = await understand(
    content, history=history, previous_state=previous,
    existing_analysis=emotion, model=model,
)
```

4. 将 frame 传给后继行为决策引擎（P0-B）。过渡期可把
   `frame.advice_preference/question_preference/silence_requested/correction`
   映射进 `dialog_policy.decide` 的输入，替代其内部正则意愿判定；
   `frame.to_dict()` 可存入 `Message.detail` 的独立 `semantic_frame` 键
   （与 `policy_state` 并列），便于排查与回放。
5. 用量记录：独立形态时 `frame.model/frame.usage` 按现有 `llm_usage.record`
   口径记录（scene="semantic"）；合并形态用量已含在分析调用中，无需重复记录。

### 5.2 灰度与回退

- 建议沿用现有白名单机制（如 `SEMANTIC_UNDERSTANDING_PERSONAS`）先试点 yui/nuan。
- 回退：停止调用 understand 即完全回到现链路；模块纯新增，无迁移、无数据库变更。
- 独立形态开关 `SEMANTIC_STANDALONE_LLM` 默认 false，生产不建议开启。

### 5.3 集成验收建议

- 用 `docs/dialogue-cases.json` 的 given/expect 口径补一组语义帧断言；
- 重点复测：朋友失业不写入用户事件、反讽不庆祝、拒绝建议后不推工具、
  安静请求简短确认、纠正后不再引用错误主体；
- 危机回归（`test_regression.py` 既有项）必须保持通过。

## 6. 验收案例对照（本地规则层实测）

| 输入 | subject | intent | advice | 关键输出 |
| --- | --- | --- | --- | --- |
| 今天领导又骂我了，哈哈，真是太棒了。 | self（actor=领导） | listen | unknown | sarcasm 标记；表层喜悦 masked；推测委屈0.6/愤怒0.45+不确定性 |
| 我朋友最近失业了，我不知道怎么安慰他。 | other/朋友 | seek_advice | allowed | 事实 subject_kind=other，不误归用户 |
| 你先别给我建议，我只想吐槽。 | self | vent | declined | act=listen，不触发求助 |
| 刚才不想听建议，现在你可以帮我分析一下。 | — | seek_advice | allowed | preference_shift=True，relation=contrast |
| 不是主管，是和我同组的同事。 | other/同事 | correction | unknown | from=主管 to=和我同组的同事；"不是主管"不入事实 |
| 他不想说话，但是我想知道该怎么办。 | other/对方 | seek_advice | allowed | silence_requested=False |
| 我只是想安静一会儿。 | self | quiet_company | declined | silence=True，追问同时关闭 |
| 我最难受的是，开会的时候我就在旁边，没出声。 | self | listen | declined（继承） | relation=supplement，focus_shift=True，新信息=在场沉默 |

## 7. 已知限制

- 规则层为数十组紧凑模式，覆盖高频信号而非完整 NLU：无标记反讽、跨句指代、
  复杂长句可能漏判；漏判按低置信度兜底并留痕，由合并形态的模型理解补充。
- 反讽共现规则可能误报（如"失败是成功之母，哈哈"），已强制记录不确定性，
  下游应结合上下文复核，不宜单凭标记反转行为。
- 本地事实抽取只取陈述子句原文，不做指代消解与概括；改写型事实依赖模型形态
  且仍受逐字校验约束（paraphrase 会被丢弃——这是刻意的保守取舍）。
- 纠正主体判定依赖"是X"片段的主语信号，罕见句式可能误判，模型形态可修正。
- 未做真实模型联调与盲评（默认测试零额度）；语义帧对下游自然度的收益需
  Codex 集成后按 role-cards-v2 验收单盲测确认。

> AI生成
