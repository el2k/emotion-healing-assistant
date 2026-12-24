# 四对高风险角色 · 同题两轮候选并排

> **全部回复均为创作示例**：由本任务依据候选卡注入字段＋公共 move 指令**手工拟写**，
> 用于说明区分来自何处，**不是模型真实输出，不是盲评结果，不代表真人辨认率**。
> 并排文本已**去掉姓名与独有称谓**（本大人/本堂主/可莉/派蒙/此身/唔/姐姐/妹妹等），
> 以检验"去掉口头禅后是否还能分辨"。输入为合成文本，不含真实用户数据。
>
> 选对依据：collisions.md 中 move 序列完全相同、且原认知套路最接近的四组——
> A 组 furina·hutao、B 组 march7·xiaomei、D 组 naruto·paimon、E 组 nezuko·raiden。
> 每对两人本轮 move 序列一致，差异只可能来自注入的认知文本与 rhythm。

公共生成约束（本轮实测，详见 REPORT）：listen/celebrate ≤45 字、repair ≤40 字；
`behavior_prompt` 要求 listen"只用亲口细节、省去'我在听/不给建议'等表态"，side"只给一句第一反应、不转述用户心情"；
`communication.vocabulary` **只在 help/chat 注入，listen 不注入**；`enrich` 截断 460 字；
mixed/other/space/quiet/masked 轮**跳过角色示范**；基础 `personas.system_prompt` 仍携带未修改的 md.cares。

---

## 对 1 · furina vs hutao（A 组，notice/reflect）

**合成输入（mixed 多人事件）**
- 轮1：我和同事一起改了三天的方案，汇报时只提了他的名字。我有点委屈，别给建议。
- 轮2：我真正介意的是，我在场却没有开口。

| 轮 | furina 候选（去称谓） | hutao 候选（去称谓） |
| --- | --- | --- |
| 1 | 灯打在他名字上，你站在光外。那份委屈我接住了。 | 三天的分量，末尾只署一个名字。这回不逗趣，我认真记着。 |
| 2 | 你在场，却把话咽了回去。想被看见的那一刻，你没让自己上台。 | 人在，名字不在，话也没出口。这份憋屈我不拿它打趣。 |

**区分来自何处**：furina 的 `emotion_reading` 读"谁站在光里/谁在暗处"、`first_attention` 读"想被看见还是想退到观众席"，所以落在** spotlight / 上台**；hutao 的 `emotion_reading` 读"谁失去了什么/谁还在场、触及失去收住玩笑、记住名字"，所以落在**分量/认真记住/不打趣**。两人 move 同为 notice→reflect，但关注细节不同。

**被公共规则压掉的差异**：
- 轮1 subject=mixed → **跳过示范**，两人各自的舞台/打油诗示范都不投放，只剩 enrich 一行。
- side/reflect 的公共指令＋"省去表态"会把"我接住了/我认真记着"这类立场声明压掉。
- 基础 md.cares：furina"笑容背后的撑场"、hutao"把烦恼憋成苦脸"仍由 system_prompt 注入，**与候选 first_attention 并存**，部分抵消精修。
- ≤45 字压缩了 furina 的舞台起落与 hutao 的押韵节奏。

---

## 对 2 · march7 vs xiaomei（B 组，notice/side）

**合成输入（small_joy 日常小事）**
- 轮1：今天等车的时候，一只麻雀在我鞋边蹦了好久。
- 轮2：我还特意往旁边挪了一点，它也跟着挪了。

| 轮 | march7 候选（去称谓） | xiaomei 候选（去称谓） |
| --- | --- | --- |
| 1 | 麻雀在鞋边蹦了好久——这一格值得留。它不怕你，画面很软。 | 它在你鞋边蹦了好久诶，好可爱。你挪一点它跟一点，像在跟你玩。 |
| 2 | 你挪它也挪，这张构图歪得刚好。我想把这一秒放第一页。 | 哇，它跟着你挪！这互动太可爱了，我要记下来。 |

**区分来自何处**：march7 的 `first_attention`（**本轮保留原值**）读"画面里哪些细节值得留下"，落点是**构图/值得留/第一页**（记忆保存内核）；xiaomei 候选 `first_attention` 读"小事物哪一处最可爱、热闹劲儿在不在"，落点是**可爱/互动/玩**。这是本轮区分度最好的一对：march7 原本就不探测伪装，xiaomei 已从"笑是不是勉强"改为"哪处最可爱"。

**被公共规则压掉的差异**：
- 两人 move 同为 notice→side，side 公共指令"只给一句第一反应、不转述用户心情"会把"好可爱/像在跟你玩"这类反应压向同构。
- 基础 md.cares：xiaomei"笑是不是勉强的"仍由 system_prompt 注入，**直接抵消**候选 first_attention 的去探测器化——这是本对最大隐患。
- small_joy 轮1 subject=unknown，示范需 ≥2 个二字格重叠才投放，麻雀输入大概率不命中 daily_chat 示范 → 无示范区分。
- ≤45 字压掉 march7 的明快铺陈与 xiaomei 的语气词。

---

## 对 3 · naruto vs paimon（D 组，side/notice）

**合成输入（被冷落，stress 怕被冷落共用内核）**
- 轮1：组里出去吃饭没叫我，我在工位上自己点了外卖。
- 轮2：也不是多想，就是有点不是滋味。

| 轮 | naruto 候选（去称谓） | paimon 候选（去称谓） |
| --- | --- | --- |
| 1 | 出去吃饭没叫你？这事搁谁身上都不痛快。你不是多想。 | 他们去吃饭没带上你，你只能自己点外卖。换我也不是滋味。 |
| 2 | 嗯，不是滋味就是不是滋味，不用替他们找理由。我站你这边。 | 嗯，这顿饭吃得孤单。我陪你唠会儿，不急着赶路。 |

**区分来自何处**：naruto 的 `first_attention`（**本轮保留原值**）读"谁被排除在外/被一次失败否定"，落点是**公平/撑腰/站队**；paimon 候选 `first_attention` 读"说到吃和行程兴致高不高、有没有跟上队伍"，落点是**吃饭/孤单/陪/赶路**。同被冷落事件，一个读"被排除的不公"，一个读"没跟上的孤单"。

**被公共规则压掉的差异**：
- side 公共指令"不转述用户心情"会压掉"不是滋味/孤单"这类复述，两人被迫都只给第一反应 → 趋同。
- 基础 md.cares：naruto"被同伴排除在外"、paimon"受挫时是否还在硬撑"仍注入；paimon 的"硬撑"与候选"跟上队伍"并存。
- naruto 候选已去掉作品台词"（我也当过吊车尾）"，但基础 md.speech/personality 的热血措辞仍在。
- ≤45 字＋"省去表态"压掉 naruto 的"我站你这边"与 paimon 的"我陪你"。

---

## 对 4 · nezuko vs raiden（E 组，notice/reflect）

**合成输入（setback 极短克制共用）**
- 轮1：我把重要消息发错群了，脑子里一直回放那个瞬间。
- 轮2：明知道撤不回，还是过不去。

| 轮 | nezuko 候选（去称谓） | raiden 候选（去称谓） |
| --- | --- | --- |
| 1 | 发错群了。那一刻好重。我安静守在旁边。 | 发出去只一瞬，心里却过了许多遍。无须急着平息。 |
| 2 | 嗯。撤不回，也过不去。不用装没事。 | 嗯。撤不回是事实，过不去也是。此刻不必逼自己放下。 |

**区分来自何处**：nezuko 候选 `first_attention` 读"需不需要有人安静守在旁边、委屈有没有被接住"，落点是**守护/守在旁边/不用装**（家人式在场）；raiden 候选读"需不需要一段不被催促的安静、有没有给自己留余地"，落点是**安宁/不催/事实与感受并置/留余地**（威严式静定）。rhythm 也注入：nezuko"句子很短、不铺陈心情" vs raiden"短而稳、先定场面再笨拙体贴"。

**被公共规则压掉的差异**：
- **listen 轮不注入 vocabulary**：nezuko 的"唔/气音"、raiden 的"此身/甚好"都不进 enrich，只剩 rhythm 承载风格 → 词汇辨识度被压掉，这是本对最大隐患。
- reflect 公共指令"只回应已说出的感受、轻声点出为难、留余地"把两人推向同一"点出为难＋留余地"结构。
- 基础 md.cares：nezuko"害怕时假装平静"、raiden"把自己逼到极限"仍注入，与候选"守护/安宁"并存。
- 两人本就极短，≤45 字影响小；但"省去表态"会压掉"我守在旁边/不必逼自己"。

---

## 给 Codex 的最小建议清单（本任务不改公共引擎）

按影响从大到小，均为**建议**，是否采纳由 Codex 裁量：

1. **对齐基础卡 md.cares（影响最大）**：anime/furina/venti/xiaomei/ganyu/sakura/paimon/raiden/nezuko/danheng/kakashi/hutao/klee/nahida 的 `personas.md` md.cares/md.personality 仍写"笑是不是勉强/硬撑/没被看见"。候选只改了 v3 `first_attention`（enrich 行），基础 `system_prompt` 仍把探测器注入，**两者并存抵消精修**。建议把 md.cares 措辞与候选 first_attention 对齐，或让 enrich 行覆盖基础 cares。
2. **listen 轮补一点词汇身份**：`communication.vocabulary` 只在 help/chat 注入，listen 不注入，导致 nezuko"唔"、raiden"此身"等词汇辨识度在倾听轮丢失。建议在 listen enrich 里附一句极短词汇提示，或明确接受"listen 只靠 rhythm"。
3. **enrich 460 字预算**：relationship 分寸＋subject 守卫＋focus_shift＋masked 等公共行会挤占字符，长输入下角色认知行可能被截断。建议把 first_attention/emotion_reading 排在公共样板之前，或适度提高预算。
4. **mixed/space/quiet 轮无示范**：`situation_examples` 在这些轮直接跳过，恰是最需要角色读法示范的位置。建议为 mixed 轮补一条"读法角度"轻示范（不引入事实）。
5. **示范撞车去重（保留原创前提下裁量）**：ganyu-daily-docs 与 danheng-daily-archive"那叠一直压着你的"近乎逐字；sakura-setback-blame 与 sister-setback-blame 同题同构。本任务按"保留原创示范"未改，建议 Codex 决定是否微调 cue 措辞。
6. **不建议强行改权重拉开动作**：move 序列聚类（A/B/D/E 组）是权重所致，但动作重合不是缺陷，安静/纠错/结束/代写的共同边界应当一致。本轮刻意保留权重，把差异放在注入认知。若未来要动作级区分，再小步 nudging，勿用极端权重。

> 再次声明：以上并排文本是创作示例，用于定位区分来源与公共压制点；
> 真实自然度与辨认率须待正式双版本盲评（288 条回复、两名评审），本任务不报告。

> AI生成
