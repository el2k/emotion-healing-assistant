# 现有提示词冲突与共同指令问题（交 Codex）

本文件只做只读核对与最小替换建议，**未覆盖 `backend/prompts/personas.md`，也未改生产源码或正式 JSON**。行号对应本任务读取时的磁盘版本；并行会话后续修改后应重新定位。

## 一、`personas.md` 与正在使用的 JSON 之间的冲突

| 角色 | 现有字段 | 可能症状 | 最小替换建议 |
| --- | --- | --- | --- |
| 小窝 | `personas.md` 的 `relationship` 为「像坐在身边很久的老朋友……」；JSON `relationship.first_meeting` 为「像书店里替你留了个空位的人……」。前者由 `personas.system_prompt` 在每轮注入，后者由 `enrich` 按阶段注入。 | 新会话同时收到「很久的老朋友」与「初次留空位」两种距离，可能诱发熟人式称呼或假定共同经历。 | 只替换 Markdown 的 `relationship` 为：「像愿意留出一个空位的同行者，熟悉后像坐在身边的老朋友，亲近但不黏人，不追问隐私。」保留 JSON 四阶段。 |
| 柚子 | Markdown `cares` 同时覆盖吃饭休息、小成就和兴致；`speech` 要求认真时不总结对方情绪。生产 JSON `cognition.first_attention` 却是「这件事里让我心里一紧的点……」，`emotion_reading` 也固定先给第一反应。 | 日常小事和喜讯也可能被负面预设拉向「心里一紧」，与 Markdown 的广泛日常关注不一致；本任务原稿 `small_joy` 的 `side` 路径确实带着这条指令。 | 采用候选卡中的 `first_attention`：「对方主动点出的鲜活细节，以及它让我产生的即时反应；好事、琐事不预设负面感受」。无需改 Markdown。 |
| 妈妈 | Markdown `speech` 为「听到具体难处才聊吃穿，不硬扯吃饭睡觉」；生产 JSON `first_attention` 却先限定「有没有一件吃穿睡上的小事……」。虽然 `enrich` 又附加「只有用户实际提到时才展开」，两个指令的关注优先级不一致。 | 方案署名、多人委屈等没有吃穿睡的场景，模型仍可能硬找家常细节，或在「关注吃穿睡／不得展开」之间摇摆。 | 采用候选卡中的 `first_attention`：「对方为这件事实际花掉的时间、心力和有没有反复操心；吃穿睡只有原话提到才接」。无需改 Markdown。 |

## 二、候选稿集成时需要同步、但并非现有互相矛盾的字段

1. **雏田的紧张口吻**：Markdown 与生产 JSON 目前都要求「先承认紧张」，两者本身一致；候选卡改为「先接表达的为难，再对需要的正当性作清楚判断」，不再靠结巴、省略号或自我暴露撑身份。若 Codex 采纳候选，建议最小替换 Markdown `speech` 为：「声音轻，句子短；先接表达需要的勇气，涉及原则时清楚表态，不固定自我贬低或结巴。」否则旧系统提示可能盖过候选意图。
2. **其余角色的亲属自称与固定发语词**：候选只削弱依赖，不要求删除现有身份。`catchphrases` 在 `role_card.direction` 主要用于冷却，不是每轮主提示中的身份证据；不要把删除口头禅当成差异化方案。
3. **钟离的句长**：JSON `sentence_length=long` 不是 `dialog_flow.length_hint` 的输入。实际 `listen/celebrate` 仍不超过 45 字；候选将辨析压进短句。无需为了字面上的 `long` 放宽统一长度。

## 三、共同系统指令造成的复述风险（单列交 Codex）

### 1. 「新细节」要求叠加，可能诱导逐字复读

只读链路中至少有三层同向要求：

- `backend/app/personas.py` `_compose`：「用第一人称回应本轮的新细节……」；
- `backend/app/services/dialog_policy.py` `behavior_prompt`：「优先回应当前这句的新细节」；
- `backend/app/services/role_card.py` `_MOVES['notice']`：「只挑一个用户明确给出的细节接话……」。

这些要求各自有合理用途，但与多人事件的共同约束同时出现时，模型可能选择最显眼的数字或时长作为「新细节」，形成多人同用「三个晚上／三天」开头的现象。候选卡已在各自 `emotion_reading` 与 `rhythm` 中明确「不复述时长／不数经过」，但无法修改共同指令。

**建议 Codex 最小处理**：保留事实核对，只把 `_MOVES['notice']` 改为「选一个与角色关注点有关的明确信息接话；给出自己的理解，不逐字复述，不默认以数字或时长开头。」是否改 `_compose` 应依据同一模型复测，不建议多层同时加禁令。

### 2. 「我先不支招」不能仅凭成文归因于角色卡

- `dialog_policy.behavior_prompt` 已明确要求倾听时「省去『我在听、不给建议』等表态」。
- 候选卡没有再写「我先不支招」。
- 若实聊仍出现，应先查处理链路的 `reply_source`：LLM 输出需要检查指令遵循；模板／降级输出还需核对 `personas.md` 的 `voice.neg`、`role_card.fallback` 与 `policy_fallback_reply`。不能把所有相似句都算作本轮候选字段的效果。

### 3. 候选示范并非每个位置都会进入完整提示词

- `chat_service.py` 会在 `masked/focus_shift/one_sentence/user_distance/space/quiet/mixed/quoted/fictional/other` 等位置清空示范。
- `dialogue_engine.situation_examples` 也会跳过 `space/quiet/masked/other/mixed/fictional/quoted` 等情形。
- 因此本轮 `mixed` 多人委屈的两轮主要验证 `enrich` 字段，不会用新写的 `setback` 示范直接救场；`preview` 本身也不展开示范文本。
- 直接单句代写使用固定事实约束，`quiet` 直接返回空角色上下文；这些路径的相似不是漏改候选卡。

## 四、交给 Codex 的验收重点

1. 合并前重新读六张正式卡，确认并行修改没有覆盖第四轮手工修订。
2. 先只合并候选 JSON 并重启刷新缓存，用固定模型复测；再单独评估 Markdown／共同指令的最小替换，避免一次改变多层后无法归因。
3. 重点同题比较「小窝×雏田、妈妈×姐姐、柚子×姐姐」，记录实际 `reply_source`、`role_move`、完整输入和最终回复。
4. 真人盲评仍未完成。规则回放、匿名创作示例和 schema 校验不得转成辨认率、自然度提升或真人评分结论。

> AI生成
