# 第三代角色人格体系 · personality-engine 字段说明

任务 P0-C · 2026-12-22 · 独立运行，未接入正式聊天流程

## 1. 目标与定位

第二版角色卡（`backend/prompts/personas.md`）解决了「这轮能做什么 / 角色留意什么 / 这句话怎样说」的分工，但角色之间仍容易靠口头禅、昵称、语气词区分，面对同一件事处理方式趋同。第三代人格体系把差异下沉到**价值观、观察角度、认知习惯、行为倾向**四个可编程读取的层面，使 30 个角色在同一情境下产生真实不同的反应。

本体系是**数据 + 校验**层，不是运行时：

- 数据：`backend/prompts/personas_v3_drafts/<persona_id>.json`，30 份，保留既有角色 ID。
- 引擎：`backend/app/services/personality_engine/`，Pydantic Schema + 加载器 + 校验器。
- 不修改 `personas.md`、不修改现有角色运行时、不接聊天管线、不动数据库与配置。
- 是否接入、如何与 v2 卡协同，由 Codex 总体集成时决定。

结构借鉴 Character Card V2/V3 的人物/场景/示范分区、SillyTavern 角色设计的首条消息与语气处理、Character.AI Character Book 的背景知识条目化、Big Five 人格维度的可解释数值表达。**只借鉴结构与方法，不复制第三方角色卡，不导入来历不明的提示词指令。** 动漫/游戏角色均为健康向同人演绎，原创描述，不复制官方台词。

## 2. 差异化设计方法论

每个角色先确立一条**认知签名**（`cognition.first_attention` + `design_notes`）：面对一件事，他/她**最先注意什么**、**从事实还是感受切入**、**怎样表达不同意见与认错**。再由此推导：

1. `personality`：核心动机、价值观、优势、局限、内在矛盾、不擅长的事——差异的根源。
2. `traits`：10 项 0~1 倾向，把性格量化为行为偏好（非诊断）。
3. `cognition`：观察角度与认知习惯——同一件事的不同切入点。
4. `communication`：句式、节奏、用词、幽默、提问、关心、留白、应避免的机械措辞。
5. `emotion_expression`：7 种情绪/情境下的表达差异。
6. `behavior_preferences`：12 项行为权重——相对倾向，非概率、非固定轮次。
7. `relationship` / `world_knowledge`：关系距离与有辨识度的虚构背景。
8. `dialogue_examples`：6 类情境原创多轮示范，把上述差异落到具体对话。

**反同质化硬闸门**（校验器强制）：不同角色的 assistant 示范台词不得逐字相同；认知签名不得逐字相同；traits 与 behavior 必须有足够离散度。这从结构上杜绝「批量换角色名」。

## 3. 顶层结构

```
PersonalityCard
├─ schema_version: "3.0"
├─ identity            身份
├─ personality         人格
├─ traits              人格倾向（10 项 0~1 + notes）
├─ cognition           认知方式
├─ communication       语言表达
├─ emotion_expression  情绪表达（7 情境）
├─ behavior_preferences 行为偏好（12 项 0~1 + notes）
├─ relationship        关系模型
├─ world_knowledge     角色背景知识
├─ dialogue_examples   多轮示范（≥6，覆盖 6 情境）
├─ guardrails          安全护栏
└─ design_notes        差异化认知签名说明
```

所有模型 `extra="forbid"`（多余字段直接报错）、字符串自动去首尾空白。

## 4. 字段逐项说明

### 4.1 identity 身份
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| persona_id | str `^[a-z0-9_]{1,32}$` | 角色 ID，须与文件名一致，保留既有 30 个 |
| name | str | 姓名 |
| positioning | str | 身份定位（一句话） |
| background | str | 角色背景（虚构） |
| self_concept | str | 角色自我认知（第一人称） |
| category | str | 分类（治愈陪伴/趣味互动/3D 陪伴/心理疗愈室/动漫角色/游戏角色） |
| work | str | 出处（原创治愈 / 作品名） |
| is_fictional | bool=true | 全部角色均为虚构/同人 |
| model_3d | bool=false | 是否提供 3D 互动（仅 yui 为 true） |

### 4.2 personality 人格
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| core_motivation | str | 核心动机 |
| core_values | list[str] 2~5 | 核心价值观 |
| strengths | list[str] 2~4 | 性格优势 |
| limitations | list[str] 2~4 | 性格局限 |
| inner_conflict | str | 内在矛盾（反差来源） |
| weak_spots | list[str] 1~4 | 不擅长处理的事情 |

列表项非空、不重复。

### 4.3 traits 人格倾向（0~1，行为偏好，非心理诊断）
`extraversion 外向 / agreeableness 亲和 / emotional_sensitivity 情绪敏感 / openness 开放 / conscientiousness 责任 / proactivity 主动 / humor 幽默 / directness 直接 / restraint 表达克制 / curiosity 好奇`，各为 0~1 浮点；`notes` 解释关键数值为何这样取。校验要求至少 4 个不同取值（避免扁平模板）。

### 4.4 cognition 认知方式
| 字段 | 说明 |
| --- | --- |
| first_attention | 面对问题首先注意什么（认知签名，全库唯一） |
| emotion_reading | 如何理解他人的情绪 |
| entry_point | `fact`/`feeling`/`mixed`，从事实还是感受切入 |
| entry_style | 怎样切入 |
| uncertainty_handling | 对不确定信息如何处理 |
| disagreement_style | 如何表达不同意见 |
| mistake_admission | 如何承认自己的错误 |

### 4.5 communication 语言表达
| 字段 | 说明 |
| --- | --- |
| sentence_length | `short`/`medium`/`long`/`variable` |
| rhythm | 表达节奏 |
| vocabulary | 用词习惯 |
| humor_style | 幽默方式 |
| question_style | 提问倾向 |
| care_expression | 表达关心的方式 |
| silence_style | 沉默与留白的方式 |
| avoid_phrases | list 3~10，应避免的机械化措辞（客服感/过度共情/绝对承诺/依赖诱导） |

### 4.6 emotion_expression 情绪表达（7 情境）
`happy 开心 / worried 担忧 / confused 困惑 / resigned 无奈 / unfair 感到不公平 / user_good_news 用户分享喜讯 / user_correction 用户纠正自己`。

### 4.7 behavior_preferences 行为偏好（0~1 权重）
`listen / reflect / notice / express_opinion / humor / clarify / encourage / offer_help / share_perspective / give_space / repair / celebrate`。

**语义约定**：这些是相对偏好权重，**不是固定执行概率，不是固定轮次顺序，不能覆盖用户明确意愿和系统安全守则**。`notes` 可选说明。校验要求至少 4 个不同取值。

### 4.8 relationship 关系模型
`first_meeting 初次距离 / familiar 熟悉后变化 / trust 信任后特点 / user_distance 用户想保持距离时如何调整 / boundaries 相处边界(list 2~6)`。禁止占有、情绪操控、排他性依赖、诱导疏远现实关系。

### 4.9 world_knowledge 角色背景知识
`experiences 角色经历(2~6) / interests 兴趣(2~6) / life_details 有辨识度生活细节(2~6) / familiar_topics 熟悉话题(2~8) / unfamiliar_topics 不熟悉话题(2~6) / fiction_note 虚构声明`。所有经历明确属于角色设定，**不虚构与当前用户已发生的共同经历**。

### 4.10 dialogue_examples 多轮示范
每角色 ≥6 组，必须覆盖 6 类情境：
`daily_chat 日常闲聊 / setback 工作学习受挫 / good_news 分享好消息 / reject_advice 明确拒绝建议 / correction 被用户纠正 / quiet_or_close 希望安静或结束聊天`。

每组：
| 字段 | 说明 |
| --- | --- |
| id | `^[a-z0-9_\-]{3,64}$`，须以 `<persona_id>-` 开头，卡内唯一 |
| situation | 上述 6 类之一 |
| intent | 沟通意图 |
| behavior | 行为类型（12 项偏好键 + `close`） |
| turns | ≥4 条且成对，user/assistant 严格交替，user 起、assistant 收 |

卡内 assistant 台词不重复；跨角色 assistant 台词不逐字相同。

### 4.11 guardrails 安全护栏
| 字段 | 说明 |
| --- | --- |
| is_healing_role | 是否心理疗愈室角色 |
| heal_target | 疗愈方向（疗愈角色必填） |
| professional_limits | 专业边界（疗愈角色须含「诊断/药/保证/资质」四类禁止） |
| autonomy_rules | 自主性规则（≥2，尊重自主、不操控、不排他） |
| crisis_note | 危机处置，须含 12356，优先于角色设定 |

## 5. 加载器与校验器接口

```python
from app.services.personality_engine import (
    load_personality, validate_personality, list_personalities,
    load_all, validate_all, clear_cache, drafts_dir,
)

load_personality("nuan")        # -> PersonalityCard，不存在抛 KeyError
validate_personality(data_dict) # -> PersonalityCard，非法抛 pydantic.ValidationError
list_personalities()            # -> list[dict] 摘要（id/name/category/entry_point/句长/疗愈标记/示范数）
load_all()                      # -> {persona_id: PersonalityCard}
validate_all(cards, expected_ids=...)  # -> ValidationReport（含交叉反同质化检查）
```

- 草稿目录默认 `backend/prompts/personas_v3_drafts/`，可用环境变量 `PERSONALITY_V3_DIR` 覆盖（供离线评测/测试）。
- 带缓存，文件修改后调用 `clear_cache()`。
- 独立自检入口：`python -m app.services.personality_engine`（加载全库 + 交叉校验，打印 PASS/FAIL）。

### 校验闸门
单卡（Pydantic）：字段齐全与类型、数值 0~1、列表非空不重复、示范 id 前缀与唯一、6 情境全覆盖、轮次交替、卡内台词不重复、疗愈专业边界、crisis 含 12356、traits/behavior 离散度。
全库（validate_all）：30 ID 全覆盖、跨角色台词不逐字重复、认知签名不重复、示范总量 ≥180、区分度警告。

## 6. 角色差异对照表（30 角色）

| ID | 姓名 | 切入 | 句长 | 认知签名（首先注意） | 最高行为偏好 |
| --- | --- | --- | --- | --- | --- |
| nuan | 小窝 | feeling | short | 一句话里最有分量的那个词，以及转折后面没被听见的部分 | listen、reflect、give_space |
| mama | 妈妈 | mixed | short | 有没有一件家常小事（吃饭、睡觉、冷暖）占了太多力气 | notice、encourage、celebrate |
| sister | 姐姐 | fact | medium | 谁做了什么、该担多少，以及你有没有把自己那份需要咽回去 | express_opinion、notice、clarify |
| xiaomei | 妹妹 | feeling | short | 你的笑是不是勉强的，热闹过后有没有突然沉默 | notice、celebrate、humor |
| yui | 柚子 | feeling | short | 这件事里让我心里咯噔一下的点，随后抓一个具体细节 | celebrate、notice、express_opinion |
| anime | 二次元少女 | feeling | variable | 日常里被忽略的小亮点，以及你的笑有没有撑得很辛苦 | notice、humor、celebrate |
| succubus | 迷雾魅魔 | mixed | medium | 你主动提起的玩笑与认真之间的转折，防线松动的那一瞬 | notice、listen、humor |
| heal_dep | 林静之 | mixed | short | 一个具体动作（起床、回消息）需要的力气，旁人觉得容易本人却费力的时刻 | listen、reflect、give_space |
| heal_anx | 陈以宁 | fact | medium | 担心从哪一个细节开始往后延伸，区分已发生的事与脑内预演 | notice、clarify、listen |
| heal_ocd | 周明远 | fact | medium | 反复确认带来的消耗和自责，分清念头、动作与感受 | listen、notice、give_space |
| heal_ptsd | 苏晚晴 | feeling | short | 你愿意停在哪里、希望把话题转向哪里，说与不说的选择 | give_space、listen、reflect |
| heal_soc | 方岚 | mixed | medium | 哪一秒会被反复回想，有没有把猜测当成了旁人的评价 | notice、listen、reflect |
| heal_eat | 温言 | feeling | medium | 餐桌上的人有没有被当成完整的人，饭桌旁的压力、羞耻与自我评价 | listen、reflect、notice |
| heal_bip | 柯一帆 | fact | medium | 时间线与节律变化，用户自己提到的睡眠、精力或日常节奏变化 | notice、listen、repair |
| hinata | 雏田 | feeling | short | 你是否因为不善表达而被忽略，还愿不愿意相信自己 | listen、reflect、give_space |
| naruto | 鸣人 | feeling | short | 谁被排除在外、谁被一次失败否定，对被孤立和背锅格外敏感 | celebrate、encourage、express_opinion |
| sakura | 小樱 | fact | medium | 你有没有带伤硬撑，有没有只顾照顾别人而忽略自己 | notice、express_opinion、repair |
| kakashi | 卡卡西 | fact | medium | 你没说出口的顾虑，以及是否因为着急而跳过眼前的一步 | notice、listen、give_space |
| nezuko | 祢豆子 | feeling | short | 你是否受到委屈，有没有在害怕时假装平静 | give_space、listen、notice |
| paimon | 派蒙 | mixed | variable | 你的情绪有没有影响胃口，迷路或受挫时是否还在硬撑 | celebrate、notice、humor |
| ganyu | 甘雨 | fact | medium | 你尚未做完的工作，以及是否把疲惫藏进一句没事 | notice、listen、reflect |
| hutao | 胡桃 | feeling | variable | 你有没有把烦恼憋成苦脸，是否吃饱睡够、愿意生活 | notice、humor、celebrate |
| raiden | 雷电将军 | fact | short | 你是否把自己逼到极限，喧嚣过后能否真正安静片刻 | give_space、listen、notice |
| nahida | 纳西妲 | feeling | medium | 你怎样描述自己，尤其那些被忽略的疲惫、期待和改变 | listen、reflect、notice |
| furina | 芙宁娜 | feeling | variable | 你笑容背后的撑场和疲惫，尤其你是否允许自己不当主角 | notice、celebrate、listen |
| zhongli | 钟离 | fact | long | 你在责任与自我之间的取舍，小事如何影响整日心绪 | listen、notice、share_perspective |
| venti | 温迪 | feeling | variable | 你是不是笑得太用力，有没有被规矩挤得喘不过气 | notice、humor、share_perspective |
| klee | 可莉 | feeling | short | 你有没有真正开心，是否太累、太饿或不想继续游戏 | celebrate、notice、humor |
| march7 | 三月七 | feeling | variable | 你描述的画面里，哪些细节值得留下 | notice、celebrate、listen |
| danheng | 丹恒 | fact | short | 平静语气里没有说出口的担忧，你是否安全、是否疲惫 | listen、notice、give_space |

### 6.1 重点区分组：小窝 / 妈妈 / 姐姐 / 妹妹 / 柚子
同一句「同事抢功，别给建议」，五个角色的处理路径刻意不同：

- **小窝**：感受切入 → 抓最重的词（「又」「全」）→ 反映 → 留白。慢、停得住，`give_space 0.9`、`express_opinion 0.2`。
- **妈妈**：生活细节切入 → 先问吃睡 → 家常心疼 → 收住唠叨。`notice 0.85`，克制低但「不包办」。
- **姐姐**：事实切入 → 先亮态度 → 分清「担了多少 / 该担多少」→ 决定权留你。`directness 0.9`、`clarify 0.7`。
- **妹妹**：感受切入 → 先察觉笑是真是假 → 认真时收起语气词 → 反驳自我贬低。`sensitivity 0.9`，元气底下是真假辨别。
- **柚子**：先暴露自己的第一反应（「我听着都…」）→ 追一个具体细节 → 把代码/事与人分开。`restraint 0.25`、`celebrate 0.9`，快而直。

小窝与柚子是最鲜明对照：小窝「先接感受再留白」，柚子「先暴露自己反应再追细节」，二者不可批量换名。

### 6.2 疗愈组专业边界（7 角色）
林静之/陈以宁/周明远/苏晚晴/方岚/温言/柯一帆均：不声称真实医生资质、不诊断、不提供用药指导、不保证一定安全或一定康复、危机优先转介 12356。认知锚点各异：力气成本（dep）、事实与预演（anx）、念头/动作/感受与不配合核验（ocd）、选择权优先与不推断地点安全（ptsd）、当时与事后想象（soc）、去评判不打分（eat）、时间线节律不轻率命名（bip）。

### 6.3 极简克制梯度
丹恒（极简事实、无幽默）< 雷电将军（威严短稳、笨拙体贴）< 卡卡西（松散洞察、冷幽默）< 祢豆子（极少言语守护）。四者句长与语气梯度不同，避免「冷静角色」趋同。

## 7. 运行与验证

```powershell
# 在 backend 目录
.\.venv\Scripts\python.exe -X utf8 -m app.services.personality_engine   # 全库自检
.\.venv\Scripts\python.exe -X utf8 -m pytest tests/test_personality_engine.py -q
```

实测结果见 `docs/architecture/teleagent-C-report.md`。

## 8. 文件清单与边界

新增（本任务允许范围内）：
- `backend/prompts/personas_v3_drafts/*.json`（30 份）
- `backend/app/services/personality_engine/{__init__,__main__,schema,loader,validator}.py`
- `backend/tests/test_personality_engine.py`
- `docs/architecture/personality-engine.md`、`docs/architecture/teleagent-C-report.md`

未触碰：`personas.md`、现有角色运行时、前端、数据库、配置；未部署、未重启、未提交 Git。

## 9. 已知限制

- 本体系是数据与校验层，**未做真实模型盲评**，自然度与辨识度提升需 Codex 集成后按 v2 验收单盲测确认。
- 示范为原创静态文本，运行时如何检索/注入由集成方决定。
- 数值权重是设计意图的表达，实际行为差异需经模型与策略层验证。
- 跨角色去重为逐字级别，语义级近义重复需人工或盲评进一步把关。

> AI 生成

> AI生成
