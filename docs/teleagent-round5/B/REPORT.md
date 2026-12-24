# 第五轮 · 任务 B 报告：17 个普通角色人格差异化精修

> 范围：anime danheng furina ganyu hutao kakashi klee march7 nahida naruto nezuko paimon
> raiden sakura succubus venti xiaomei（17 人）。**未触碰**六个试点（nuan yui mama sister
> hinata zhongli）与七个 heal_ 角色，未改任何生产源码、正式卡、personas.md、其他会话目录、
> AI_WORKLOG、Git 历史、Docker、数据库。唯一写入目录 `docs/teleagent-round5/B/`。
> 全程本地 Python（backend\.venv\Scripts\python.exe -X utf8 -B），只用合成文本，
> 不调用远程模型/付费服务，不读密钥与用户数据。**真人盲评尚未完成，本报告不报告
> 自然度提升或真人辨认率；examples.md 的并排文本均为创作示例。**

## 1. 做了什么

1. 只读核对运行时链路（personas.md、personas_v3_drafts/、dialogue_engine.py、role_card.py、
   chat_service.py、demonstration_service.py、llm_reply.py、dialog_policy.py、dialog_flow.py、
   personality_engine/schema+validator+loader）。
2. 运行 `probe.py` 采集 23 角色×9 案例×2 轮基线（`baseline-preview.json`，只读推演）。
3. 写 `collisions.md`：17 人各找一位最易混淆对象，举证共用套路与 move 聚类（静态，非真人混淆率）。
4. 制作 `cards/` 17 张完整 JSON 副本：从原卡复制，**每人只改 1–3 处运行时注入字段**，
   保留原设定、原创示范、权重、traits、guardrails、relationship、ID 全部不动（`edit-log.json` 逐字段记录）。
5. 写 `examples.md`：4 对高风险角色同题两轮并排（去姓名/称谓），标注区分来源与被公共规则压掉的差异，
   附给 Codex 的最小建议清单。
6. 写 `validate.py` 并运行：内存替换校验＋独立进程 preview 对比（`validation-result.json`）。

## 2. 运行时真正读取的字段（效果来源界定）

`dialogue_engine.enrich` 在 listen 轮注入：mixed 且非 focus_shift 取 `cognition.emotion_reading`
（"按这个角度回应，不复述整件事：X"）；否则取 `cognition.first_attention`（"留意X。只有用户实际提到时才展开。"）；
再附 `communication.rhythm`（space 轮取 silence_style）。repair 取 `cognition.mistake_admission`；
celebrate 取 `emotion_expression.user_good_news`；help/chat 取 `communication.vocabulary`
（chat 且问兴趣时附 `world_knowledge.interests[:2]`）；非 close/goodnight 附 `relationship.{stage}`。
**enrich 截断 460 字。** `choose_move` 只用 5 个 behavior 权重（notice/reflect/express_opinion/
give_space/share_perspective）＋6 个 traits（conscientiousness/emotional_sensitivity/extraversion/
restraint/openness/directness）。`dialogue_examples` 仅经 `situation_examples` 在
listen→setback / celebrate→good_news / chat→daily_chat / repair→correction / 拒绝建议→reject_advice
且 subject=self、非 masked/space/quiet、cue 与输入 ≥2 个二字格重叠时投放。

**不被运行时注入、本轮不以其为效果来源的字段**：personality.*、cognition.entry_point/entry_style/
uncertainty_handling/disagreement_style、communication.sentence_length/humor_style/question_style/
care_expression/avoid_phrases、emotion_expression（除 user_good_news）、behavior_preferences（除上述 5 个）、
relationship.boundaries、world_knowledge（除 interests）、guardrails、design_notes、identity（除 persona_id）。
基础人设由 `personas.md` 经 `personas.system_prompt` 注入（personality/speech/cares/relationship/
scenario/boundary），**不在本任务可改范围**。

> 关于"能在接话中改变看法"：`disagreement_style`/`uncertainty_handling` 不被运行时注入，
> 改变看法由引擎 `focus_shift` 处理＋保留的原创示范承载，本轮文本编辑不直接产生该效果，如实说明。

## 3. 验证结果（实测）

命令：`backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round5\B\validate.py` → **RESULT: PASS**

| 检查 | 结果 |
| --- | --- |
| 内存替换 30 张 validate_all | ok=True，count=30，examples=180，errors=[]，warnings=[] |
| 17 张候选 validate_personality（schema/身份/ID/guardrails/boundaries/示范ID与情境） | 全部通过 |
| 不变性（identity/guardrails/boundaries/stages/示范逐字/权重/traits/personality/world_knowledge） | 17/17 all_ok |
| 独立进程（PERSONALITY_V3_DIR＋导入前离线开关）validate_all | ok=True，count=30 |
| 同一组开发消息 preview：动作/权限差异（behavior/move/subject/advice/question/stage） | **0 处** |
| 实际进入 context 的修改 | **198 个轮次**（注入认知文本变化） |
| 缺失字段（listen 未注入注意力/读法、celebrate 缺公共约束） | 无 |
| first_attention 跨 30 张唯一性 | 无重复 |
| 仍然相似的 move 组（17 人内部，权重未改） | furina·hutao·klee·sakura / march7·xiaomei / naruto·paimon / nezuko·raiden |

动作/权限零差异是**刻意结果**：保留全部权重与 traits，安静/纠错/结束/代写等共同边界一致，
差异只落在注入认知。move 聚类保留（动作重合非缺陷）。

复现命令（仓库根目录 PowerShell）：
```powershell
backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round5\probe.py            # 基线（只读）
backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round5\B\_build_cards.py    # 生成候选副本
backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round5\B\validate.py        # 校验＋preview对比
backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round5\B\_show_diff.py      # 注入前后对照
```

## 4. 逐卡改动与保留（共 39 处编辑）

| 角色 | 编辑数 | 改动字段 | 保留的鲜明字段 |
| --- | --- | --- | --- |
| anime | 3 | first_attention·emotion_reading·user_good_news | — |
| danheng | 2 | first_attention·emotion_reading | good_news（极简无追问） |
| furina | 2 | first_attention·emotion_reading | good_news（掌声/加演，无追问） |
| ganyu | 3 | first_attention·emotion_reading·user_good_news | — |
| hutao | 2 | first_attention·emotion_reading | good_news（敲锣/庆祝诗） |
| kakashi | 2 | first_attention·emotion_reading | good_news（折角，不夸张） |
| klee | 3 | first_attention·emotion_reading·user_good_news | — |
| march7 | 2 | emotion_reading·user_good_news | **first_attention（画面值得留下的细节，本就独特）** |
| nahida | 2 | first_attention·emotion_reading | good_news（种子冒芽） |
| naruto | 1 | user_good_news | **first_attention（谁被排除/背锅）＋emotion_reading（自我经历接住）** |
| nezuko | 2 | first_attention·emotion_reading | good_news（唔！真好） |
| paimon | 3 | first_attention·emotion_reading·user_good_news | — |
| raiden | 2 | first_attention·emotion_reading | good_news（甚好/值得停留） |
| sakura | 2 | first_attention·user_good_news | **emotion_reading（分清落在头上与全是错，本就鲜明）** |
| succubus | 3 | first_attention·emotion_reading·user_good_news | — |
| venti | 2 | first_attention·emotion_reading | good_news（填进副歌） |
| xiaomei | 3 | first_attention·emotion_reading·user_good_news | — |

核心修法：
- **去隐藏痛苦探测器**：first_attention 从"笑是不是勉强/硬撑/没被看见"改为角色专属、可观察、
  且适用于日常与好消息的注意力（如 march7 画面、naruto 被排除、paimon 吃与行程、hutao 失去、
  raiden 安宁、nezuko 守护、succubus 玩笑↔认真转折）。
- **emotion_reading 从复述风格改为多人读法**：先认谁经历了什么/谁被落下/谁担责，只接用户自己那份，不替旁人补写。
- **user_good_news 修缺陷**：去掉违规追问（anime/march7/paimon/klee/xiaomei，celebrate 轮 allow_question=False）、
  凭空补写努力（ganyu"反复修改"、naruto/sakura"挣来的"）、把好消息读成隐藏重量（succubus"轻松背后的重量"）、
  共享模板"比你还激动/兴奋"（naruto/paimon/klee/xiaomei）。
- **去共享道具撞车**：klee/xiaomei 的"星星"分别改为"背包宝藏"/"兔子贴纸"（各自专属）。
- **不用极端权重、夸张口癖、作品台词、重复道具、编造用户经历制造差异**；naruto 保留原自我袒露，未新增作品台词。

## 5. 三类分级（附每卡依据，不凑数量）

### 建议优先试用（9）
| 角色 | 依据 |
| --- | --- |
| anime | 修掉 good_news 违规追问＋中心探测器"笑撑"→标题/语气亮；日常与好消息不再预设伪装，收益明确。 |
| ganyu | 修掉 good_news 凭空"反复修改"＋隐藏疲惫→事务收尾；多人读法落到分担。遗留 daily 示范与 danheng 撞车（保留原创）。 |
| klee | 修掉 good_news 追问＋共享"星星"→背包宝藏；探测器"真正开心/累饿"→新发现/玩兴，与 paimon 分开。 |
| march7 | first_attention 本就独特（保留），只修 emotion_reading 风格复述＋good_news 违规追问，低风险明确修复。 |
| naruto | first_attention/emotion_reading 本就鲜明（保留），仅 1 处 good_news 微修（去共享模板＋凭空"挣来的"）。 |
| paimon | 修掉 good_news 追问＋探测器"硬撑/胃口"→吃/行程/跟上；多人读法落到被落下，与 naruto 分开。 |
| sakura | emotion_reading 本就鲜明（保留），修 first_attention"带伤硬撑"→揽责边界＋good_news 凭空"挣来的"。 |
| succubus | 修掉 good_news"轻松背后的重量"（把好消息读成负担）＋探测器→玩笑认真转折；多人读法不猜心。 |
| xiaomei | 修掉中心探测器"笑是不是勉强"→哪处最可爱＋good_news 追问＋共享"星星"→专属贴纸；与 march7 区分度最好。 |

### 小范围复核（8）
| 角色 | 依据 |
| --- | --- |
| danheng | 探测器→事实核对、读法→责任，改善明确；但与 kakashi 洞察型相近、daily 示范与 ganyu 撞车、基础 md.cares 抵消，需对齐 cares 后复核。 |
| furina | 撑场→被看见/退场、读法→光暗；但 A 组 move 与 hutao/klee/sakura 全同、mixed 跳过示范、基础 cares 抵消，需复核压缩后是否仍可辨。 |
| hutao | 苦脸→失去/语气放轻、读法→失去；但"语气放轻"仍偏读心、A 组全同、基础 cares 抵消，需复核。 |
| kakashi | 顾虑→翻页跳步、读法→算账；与 danheng 相近、基础 cares 抵消，需复核。 |
| nahida | 被忽略→比喻角度、读法→位置；C 组 move 与 hinata 全同、基础 cares 抵消，需复核。 |
| nezuko | 假装平静→守护在场、读法→护着；E 组与 raiden 全同、**listen 不注入 vocabulary（唔/气音丢失）**、基础 cares 抵消，需复核词汇身份。 |
| raiden | 逼到极限→安宁留余地、读法→担责；E 组全同、**listen 不注入 vocabulary（此身/甚好丢失）**、基础 cares 抵消，需复核。 |
| venti | 笑太用力→规矩空隙、读法→被挤；基础 md.cares"笑得太用力"抵消、与 hutao 诗歌逗趣相近，需复核。 |

### 维持原版（0）
本轮无。依据：17 张原卡每张至少一处运行时注入字段存在缺陷（隐藏痛苦探测器 / good_news 违规追问 /
凭空补写努力 / 把好消息读成隐藏重量 / emotion_reading 复述风格），均值得修；first_attention 本就独特的
march7、naruto 也仍有 good_news 缺陷。按"不凑数量"，不强行设维持原版条目。

## 6. 遗留问题与限制（交 Codex 裁量）

1. **基础 md.cares 抵消（最大遗留）**：personas.md 是生产数据，不在本任务可改范围。anime/furina/
   venti/xiaomei/ganyu/sakura/paimon/raiden/nezuko/danheng/kakashi/hutao/klee/nahida 的 md.cares 仍写
   "笑是不是勉强/硬撑/没被看见"，经 system_prompt 注入，与候选 first_attention 并存抵消精修。
   建议 Codex 对齐 md.cares 或让 enrich 行覆盖基础 cares（详见 examples.md 建议 1）。
2. **listen 不注入 vocabulary**：nezuko"唔"、raiden"此身"等词汇身份在倾听轮丢失，只剩 rhythm 承载风格。
3. **move 聚类保留**：权重未改，A/B/D/E 组动作重合（非缺陷，共同边界应一致）。
4. **示范撞车保留**：ganyu-daily-docs 与 danheng-daily-archive"那叠一直压着你的"近乎逐字；
   sakura-setback-blame 与 sister-setback-blame 同题同构。按"保留原创示范"未改。
5. **无真人盲评**：不报自然度/辨认率。examples.md 并排文本为创作示例，非模型输出。
6. **改变看法**：由引擎 focus_shift＋保留示范承载，非本轮文本编辑直接产生。

## 7. 交付文件（均在 docs/teleagent-round5/B/）

- `collisions.md` — 17 人静态混淆分析（共用套路、move 聚类、逐人举证、精修后仍相似组）。
- `cards/*.json` — 17 张完整候选副本（每人 1–3 处编辑，其余原样）。
- `edit-log.json` — 逐字段 old/new 改动记录。
- `examples.md` — 4 对高风险角色同题两轮并排＋公共压制点＋给 Codex 最小建议清单。
- `validate.py` — 内存替换校验＋独立进程 preview 对比（含 --preview-worker 子进程模式）。
- `validation-result.json` — 实测校验与对比结果。
- `REPORT.md` — 本报告。
- 过程文件：`baseline-preview.json`（probe 基线）、`baseline-summary.txt`、`card-digest.txt`、
  `_digest.py`、`_build_cards.py`、`_show_diff.py`、`_injection-diff.txt`、`baseline-preview.err.txt`。

> 等待 Codex 统一验收。本任务未接入生产，未改公共引擎与正式卡。

> AI生成
