# 字段消费核对 · 哪些 v3 字段真实参与生成

核对对象：`backend/prompts/personas.md`、`personality_engine`（schema/loader/validator）、`dialogue_engine.choose_move / enrich / situation_examples`、`role_card.plan`，并旁证 `chat_service`、`demonstration_service`、`dialog_flow.length_hint`、`llm_reply._policy_violation`。行号以当前工作区为准。

结论先行：**v3 JSON 不是整卡注入**。每轮只选取少量字段拼成不超过 460 字的「本轮角色表达」，再叠加 `personas.md` 的口头禅/节奏/语料与行为指令。差异化必须落在下面「真实消费」的字段上；其余字段只供后台展示、解释与校验。

## 一、真实参与生成的字段

### 1. choose_move（dialogue_engine.py:50-76）——只在 behavior=listen 且非 quiet 时调用
消费 5 个行为权重 + 5 个 traits，算出 notice/reflect/side/space/connect 五个动作分：

| 动作 | 公式 | 消费的 v3 字段 |
| --- | --- | --- |
| notice | b.notice + .08·t.conscientiousness | behavior_preferences.notice、traits.conscientiousness |
| reflect | b.reflect + .08·t.emotional_sensitivity | behavior_preferences.reflect、traits.emotional_sensitivity |
| side | b.express_opinion + .16·t.extraversion | behavior_preferences.express_opinion、traits.extraversion |
| space | b.give_space − .23 + .08·t.restraint | behavior_preferences.give_space、traits.restraint |
| connect | b.share_perspective + .08·t.openness | behavior_preferences.share_perspective、traits.openness |

另有上下文修正：focus_shift 直接返回 reflect；「我最难受/真正介意」reflect+.72；masked 或主体为 other/mixed/quoted 时 notice+.54；vent 时 side+.22；同话题长消息 connect+.48；上一轮动作 −.48。`preferences` 参数来自 `personas.md` 的 rhythm 序列（编辑软偏好，+.17/(i+1)），**不是 v3 字段**。

未被 choose_move 消费的行为权重：listen、humor、clarify、encourage、offer_help、repair、celebrate。未被消费的 traits：agreeableness、proactivity、humor、directness、curiosity。

### 2. enrich（dialogue_engine.py:88-148）——按 behavior/move 选取字段，总长截断 460 字

| 本轮情形 | 注入的 v3 字段 | 行号 |
| --- | --- | --- |
| behavior=repair | cognition.mistake_admission | 124 |
| behavior=celebrate | emotion_expression.user_good_news | 126 |
| one_sentence（单句代写） | 固定通用文案，**不取任何 v3 字段** | 127-128 |
| behavior=help（非代写） | communication.vocabulary | 130 |
| behavior=listen | cognition.first_attention；move=space 取 communication.silence_style，否则 communication.rhythm | 132-133 |
| behavior=chat | communication.vocabulary；用户问兴趣时取 world_knowledge.interests[:2] | 135-137 |
| 非 close/goodnight/代写 | relationship.{first_meeting｜familiar｜trust｜user_distance}（按关系阶段） | 138-139 |
| move=quiet | 返回空串，**不取任何 v3 字段** | 119-120 |

关系阶段判定（96-110）：明确「保持距离」→user_distance；「我信任你」→trust；历史 user 消息≥3→familiar；否则 first_meeting。主体/转折/反讽另注入固定提示语（非 v3 字段）。

### 3. situation_examples（dialogue_engine.py:191-220）——v3 示范的唯一消费点，且是兜底
- 情境映射：repair→correction、celebrate→good_news、chat→daily_chat、listen→setback；reason 为 explicit_listen/explicit_no_question→reject_advice。
- 跳过条件：move∈{space,quiet}、masked、主体∈{other,mixed,fictional,quoted}、文本含「记住/记得/上次/之前说」。
- 过滤：`_policy_violation`（建议/追问标记）命中即跳过；回复含「你说，我听｜这份.*被听见｜那就让这｜一定会｜保证你」跳过；cue 与当前文本二元汉字重叠≥2 才取；只返回一组 cue/reply。
- **chat_service.py:426-441**：示范主源是 `demonstration_service.retrieve`（读 `personas.md` 的 examples 与离线语料 `_DEMOS`，**不是 v3 dialogue_examples**）；仅当主源为空且未命中 masked/focus_shift/one_sentence/space/quiet/other 主体时，才回退到 `situation_examples`。因此 v3 六类示范是「兜底语气样本」，不是每轮必注入。

### 4. role_card.plan（role_card.py:89-137）——消费的是 personas.md，不是 v3 JSON
`_load`（70-86）从 `personas.get(pid)` 取 catchphrases/rhythm/voice，组装 v2 卡；v3 profile 仅在 listen 分支传给 `choose_move`。`direction`（149-157）用固定 `_MOVES` 文案＋口头禅冷却；`fallback`（160-175）从 personas.md voice 语料兜底。**改 v3 JSON 不会改变口头禅、节奏序列与兜底语料**——那些在 personas.md，本任务不动。

### 5. 篇幅与展示
- `dialog_flow.length_hint`（160-179）按 behavior 定字数：listen≤45、celebrate≤45、repair≤40、help 60-90、chat≤60、close≤30；quiet≤12、代写一句。**不读 communication.sentence_length**。zhongli 的 sentence_length=long 只是设定，实际 listen 回复仍受 45 字上限约束，节奏文案必须在短句内成立。
- `dialogue_engine.preview`（184-188）与后台推演展示 first_attention、core_values、traits、relationship 各阶段、行为权重——供人工对照，不直接进模型。
- `loader.list_personalities`（81-82）摘要 entry_point、sentence_length。

## 二、只供展示/解释/校验、不进生成的字段

personality.core_motivation/strengths/limitations/inner_conflict/weak_spots；cognition.emotion_reading/entry_point/entry_style/uncertainty_handling/disagreement_style；communication.sentence_length/humor_style/question_style/care_expression/avoid_phrases；emotion_expression 除 user_good_news 外全部；behavior_preferences 的 listen/humor/clarify/encourage/offer_help/repair/celebrate；relationship.boundaries；world_knowledge 除 interests[:2] 外全部；guardrails（仅 schema 校验，危机处置在 dialog_policy/emotion）；design_notes。

这些字段仍按原 schema 保留并打磨（保证后台解释与盲评材料一致），但**不能指望它们改变线上输出**。

## 三、对候选稿设计的约束

1. 辨识度优先落在：first_attention、rhythm、silence_style、vocabulary、mistake_admission、user_good_news、relationship 四阶段、interests[:2]、5 个 choose_move 权重＋5 个 traits、六类示范（兜底）。
2. 消费字段要短：enrich 总长 460 字，first_attention/rhythm/阶段文案过长会被截断，丢失辨识度。
3. 代写（one_sentence）与 quiet 路径不消费 v3 字段，候选稿无法直接改变这两条路径的口吻；其差异化来自 personas.md voice 与系统提示词。这是本轮的已知边界，需在盲评中单独观察。
4. masked/other 主体/focus_shift 路径跳过示范，辨识度全靠 enrich 文本＋固定主体提示，候选稿的 first_attention/rhythm 必须在这些路径下也能拉开差距。
5. 拒绝建议处（reject_advice 示范与 listen 路径）不得含 `_policy_violation` 的建议/追问标记，也不得用隐性建议或反问替代——候选稿已逐条核对。

> AI生成
