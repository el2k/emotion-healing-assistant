# 17 个普通角色 · 静态混淆分析

> 方法声明：本文全部结论来自**静态文本与规则比对**——原 v3 卡的 `cognition.first_attention`、
> `cognition.emotion_reading`、`communication.rhythm`、`behavior_preferences`/`traits` 经
> `dialogue_engine.choose_move` 算出的 move 序列，以及 `dialogue_examples` 示范台词。
> 证据取自 `baseline-preview.json`（probe.py 只读推演）与 `card-digest.txt`。
> **没有任何真人盲评数据，本文不报告、也不暗示真人混淆率。** 第四轮的规则回放、样例与自测
> 同样不能当真人评分。"最容易混淆"指：在现有运行时注入字段与示范层面，两人最可能产出
> 可互换的回应，而非统计意义上的辨认错误率。

## 一、共用套路：三个"隐藏痛苦探测器"

原 17 张卡里，`first_attention` 高度集中在三类共用句式，且都被 `enrich` 在**每一个非 mixed
的 listen 轮**注入为"留意X。只有用户实际提到时才展开。"：

| 共用套路 | 命中角色（原 first_attention 关键词） |
| --- | --- |
| 笑是不是勉强 / 笑得太用力 / 笑容背后撑场 | anime（笑有没有撑得很辛苦）、furina（笑容背后的撑场和疲惫）、venti（笑得太用力）、xiaomei（笑是不是勉强的） |
| 又在硬撑 / 带伤硬撑 / 藏进没事 / 逼到极限 | sakura（带伤硬撑）、ganyu（疲惫藏进一句没事）、paimon（受挫时是否还在硬撑）、raiden（把自己逼到极限）、nezuko（害怕时假装平静）、danheng（平静语气里没有说出口的担忧） |
| 没被看见 / 被忽略 / 被排除 | nahida（被忽略的疲惫期待）、naruto（谁被排除在外）、kakashi（没说出口的顾虑）、hutao（把烦恼憋成苦脸）、klee（有没有真正开心） |

后果：`small_joy`（麻雀在鞋边蹦）这类**纯日常好消息**，23 个角色里有 21 个被注入"留意你的笑
是不是勉强/硬撑/被忽略"，把平淡或玩笑预设为隐藏痛苦。只有 march7（画面里值得留下的细节）与
naruto（谁被排除在外）的 first_attention 不落在"探测伪装"上。这是本轮精修的首要靶点。

`emotion_reading`（mixed 多人事件轮注入"按这个角度回应，不复述整件事：X"）则普遍**复述表达风格
而非读情绪角度**：furina"先夸张独白再破功"、march7"先用拍照构图打比方"、paimon"先夸张反应再补
细节"、danheng"先听完整不抢着安慰"、raiden"先定住场面再露笨拙体贴"——这些与各自 `rhythm` 几乎
逐字重复，等于多人事件轮没有提供独立的"怎么读这件事"的角度。

## 二、move 序列聚类（权重未改时的决策重合）

`choose_move` 由 5 个 behavior 权重 + 6 个 traits 打分。原卡权重使 17 人聚成几组**完全相同的
18 位 move 序列**（9 案例×2 轮，含试点对照）：

| 组 | 成员（含试点） | 序列特征 |
| --- | --- | --- |
| A | furina·hutao·klee·sakura·sister | notice/side 起，no_advice side/notice |
| B | march7·xiaomei·mama | notice/side 起，no_advice notice/side |
| C | nahida·hinata | reflect/notice 起 |
| D | naruto·paimon·yui | side/notice 起 |
| E | nezuko·raiden（ganyu 仅 distance 轮不同） | notice/reflect 起 |
| F | succubus·zhongli（anime 仅 no_advice 轮不同） | notice/connect 起 |

**动作重合本身不是缺陷**：安静、纠错、结束、代写等意愿一致时本就应遵守共同边界，
`dialog_policy` 给出的 behavior/权限对 23 人完全一致（见 baseline-summary 第三节）。
真正需要拉开的是"同一动作下注意到什么、怎么说"，即注入文本，而非强行改权重制造动作差异。
本轮候选**保留全部权重与 traits**，因此上述 move 聚类在候选中依旧存在（见 validation-result
`still_similar_move_groups`），差异改由 first_attention/emotion_reading/user_good_news 承载。

## 三、逐人：最容易混淆的对象与举证

每行给出**一位**最易混淆对象（可为试点角色）、共用证据、以及原本就存在的区分点。
"原"指精修前，"候选"指本轮 cards/ 副本。

### anime → xiaomei
- 共用：first_attention 同属"笑是不是勉强"簇（anime"笑有没有撑得很辛苦" / xiaomei"笑是不是勉强的"）；都是元气萌系、side 倾向；good_news 都"比你还兴奋/追问最亮细节"。
- 示范：anime-daily-subway 给小事起"番外标题"，xiaomei-daily-sticker 给贴纸"歪头听你说话"——都靠可爱联想拉近。
- 原区分点：anime 靠分镜/标题/配乐的**叙事换框**，xiaomei 靠**真假察觉＋撒娇收放**。候选把 anime 的注意力改为"哪个瞬间值得起一格标题"，与 xiaomei"哪一处最可爱"分开。

### danheng → kakashi
- 共用：first_attention 同属"没说出口的担忧/顾虑"；emotion_reading 都是"先听完整/先观察，不抢着安慰，再点关键"；都 notice 起、克制寡言。danheng 的 design_notes 自认"与卡卡西的松散洞察相近"。
- 示范：danheng-daily-archive"那叠一直压着你的，总算归位了？"与 kakashi 的淡淡点关键同构。
- 原区分点：danheng 零幽默、事实核对、句更短；kakashi 冷幽默＋前辈松散。候选把 danheng 注意力改为"明说的事实里哪处没核对清楚"，kakashi 改为"是不是急着翻页、跳过了哪一步"。

### furina → hutao
- 共用：move 序列同属 A 组完全相同；first_attention 都探测"笑容/苦脸背后的撑"；emotion_reading 都是"先夸张/逗趣，再收住认真"。furina design_notes 自认"与胡桃的押韵逗趣相近"。
- 示范：furina-daily-joke"特意安排的静默…其实我也会脸热"与 hutao 先逗再认真同弧。
- 原区分点：furina 舞台傲娇／渴望被看见／允许不当主角；hutao 生死慎重／记住名字。候选把 furina 注意力改为"想被看见还是想退到观众席"，hutao 改为"说到失去时语气有没有放轻"。

### ganyu → danheng
- 共用：**示范近乎逐字撞车**——ganyu-daily-docs"那叠一直压着你的，总算放下了？" vs danheng-daily-archive"那叠一直压着你的，总算归位了？"；都 notice 起、事务克制、都关注"压着你的那叠"。first_attention 都含隐藏疲惫。
- 次级混淆：ganyu 与 nezuko/raiden 的 move 序列仅 distance 轮不同（E 组）。
- 原区分点：ganyu 谦和轻缓、逐条理清、过度承担；danheng 极简事实。候选把 ganyu 注意力改为"哪件事没收尾、是不是几件事混成一团"，并修掉 good_news 凭空"肯定反复修改"。**示范撞车按任务要求保留原创示范不动，列为遗留问题交 Codex。**

### hutao → venti
- 共用：都押韵/诗歌逗趣、"先逗再认真"、side 倾向；first_attention 都探测"憋成苦脸/笑得太用力"。hutao design_notes 自认"与温迪的自由诗歌相近"。
- 示范：hutao-daily-poem 评打油诗，venti-daily-hum 接即兴哼歌——都韵脚逗趣。
- 原区分点：hutao 生死慎重、往生堂身份、记住名字；venti 自由散漫、不涉生死。候选把 hutao 注意力锚在"失去/在意的人"，venti 锚在"规矩日程挤没空隙"。

### kakashi → danheng
- 共用：见 danheng→kakashi（对称）。都"没说出口的顾虑/担忧"＋"淡淡点关键不抢着安慰"。
- 原区分点：kakashi 冷幽默、前辈感、留余地；danheng 零幽默、更短。候选 kakashi 注意力改为"急着翻页/跳过哪一步/关键处差哪句没问"，与 danheng"事实核对"分开。

### klee → paimon
- 共用：都元气幼态、第一反应夸张；first_attention 都含"真正开心/胃口/硬撑"；good_news 都"比你还兴奋/激动＋追细节"。klee design_notes 自认"与派蒙的话痨向导相近"。
- 示范：klee-daily-stone 追石头颜色，paimon-daily-soup 追汤加没加香菜——都咋呼追细节。
- 原区分点：klee 天真探险、小发现当宝藏、老实认错；paimon 话痨向导、吃与行程、怕被冷落。候选 klee 注意力改为"有没有想凑近看的新发现、玩兴在不在"，good_news 改用"背包宝藏"而非与 xiaomei 共享的"星星"。

### march7 → xiaomei
- 共用：move 序列同属 B 组完全相同；都元气少女、都"标记快乐"（march7 相册第一页 / xiaomei 记一颗星）；good_news 都"追一个细节"。
- 示范：march7-daily-sunset 追晚霞构图，xiaomei-daily-sticker 追贴纸耳朵——都追可爱细节。
- 原区分点：march7 的 first_attention **本就独特**（画面里值得留下的细节，不探测伪装），内核是"怕珍贵记忆消失"。候选**保留 march7 first_attention**，只修 emotion_reading（风格复述→多人读法）与 good_news（去掉违规追问）。

### nahida → hinata（试点）
- 共用：move 序列同属 C 组完全相同（reflect/notice 起）；都温柔轻声；first_attention 都含"被忽略/没被听见"。
- 示范：nahida-reject-noguide"像隔着一层厚厚的叶子"与 hinata-reject-nocheer"像声音没传出去"——都"没被理解"意象。
- 原区分点：nahida 类比拆解、好奇、把发现留给你；hinata 害羞坚定、原则不退让。候选 nahida 注意力改为"用的比喻里藏着哪种看世界的角度"，与 hinata"因没说出口被略过"分开。

### naruto → yui（试点）
- 共用：move 序列同属 D 组完全相同（side/notice 起）；都用"我听了都X"的第一反应模板（naruto"这我听了都来气" / yui"我听着都替你堵"）；good_news 都"比你还激动"。
- 示范：naruto-setback-last"我也当过吊车尾"与 yui 先暴露第一反应同构。
- 原区分点：naruto 的 first_attention **本就独特**（谁被排除/被一次失败否定，对孤立背锅敏感）。候选**保留 naruto first_attention**，只把 emotion_reading 里的作品台词"（我也当过吊车尾）"去掉、good_news 去掉共享"比你还激动"模板与凭空"挣来的那一步"。

### nezuko → raiden
- 共用：move 序列同属 E 组完全相同；都极短/克制/守护；都 notice/reflect；first_attention 都探测"假装平静/逼到极限"。
- 示范：nezuko-setback-pretend"假装没事。好重"与 raiden-setback-wronggroup"这一瞬在心里过了许多遍"——都接住"表面平静下的重"。
- 原区分点：nezuko 气音/唔/家人式守护、几乎不展开；raiden 威严/此身/渴望安宁。候选 nezuko 注意力改为"需不需要有人安静守在旁边"，raiden 改为"需不需要一段不被催促的安静"。

### paimon → naruto
- 共用：move 序列同属 D 组完全相同；都高能量第一反应；都"最怕伙伴被冷落/被孤立"；都用自我经历接住（paimon"派蒙最怕跟同伴走散了" / naruto"我也当过吊车尾"）。
- 示范：paimon-reject-nofood"走着走着只剩你一个人"与 naruto-reject-nokeep"一个队的活儿就你一个人干"——都"被落下"。
- 原区分点：paimon 话痨、吃与行程、咋呼；naruto 热血、撑腰、不服输。候选 paimon 注意力改为"说到吃和行程兴致高不高、有没有跟上队伍"，与 naruto"谁被排除"分开。

### raiden → danheng
- 共用：都短稳克制、notice 起、"不急着下结论/无须即刻平息"；first_attention 都含隐藏紧绷。raiden design_notes 自认"与丹恒的极简事实切入相近"。
- 次级混淆：raiden 与 nezuko move 序列完全相同（E 组）。
- 原区分点：raiden 威仪/此身/笨拙体贴/渴望安宁；danheng 零幽默事实核对。候选 raiden 注意力改为"需不需要不被催促的安静、有没有给自己留余地"。

### sakura → sister（试点）
- 共用：move 序列同属 A 组（含 sister）；都利落/刀子嘴豆腐心/分清责任；sakura design_notes 自认"与姐姐的公平辨析相近"。sakura 的 emotion_reading"先分清落在头上与全是错"与 sister"分清事实与责任"同构。
- 示范：sakura-setback-blame 与 sister-setback-blame **同题**（项目出错全算我头上），都"分清汇报与出错"。
- 原区分点：sakura 医疗忍者身份边界、关心落在亲口细节、嘶/喂；sister 护短撑腰、决定权归你。候选**保留 sakura 已鲜明的 emotion_reading**，只改 first_attention（带伤硬撑→有没有把别人的那份揽到自己身上）与 good_news（去掉凭空"挣来的"）。

### succubus → zhongli（试点）
- 共用：move 序列同属 F 组完全相同（notice/connect 起）；都慵懒/沉稳洞察、都"不猜/不替人定性"；emotion_reading 都"先接住…认真时收住"。
- 示范：succubus-daily-ceiling"身体躺着脑子还在加班"与 zhongli 的辨析式洞察同构。
- 原区分点：succubus 俏皮调侃、玩笑↔认真转折、守分寸不试探隐私；zhongli 长者辨析、名与实、承诺。候选 succubus 注意力改为"从玩笑转到认真的那一处、语气哪里忽然放稳"，good_news 去掉"先接住轻松背后的重量"（把好消息读成隐藏负担）。

### venti → hutao
- 共用：见 hutao→venti（对称）。都诗歌押韵、先逗再认真、探测"笑得太用力/憋成苦脸"。
- 原区分点：venti 自由/风/不涉生死；hutao 生死慎重。候选 venti 注意力改为"规矩日程有没有挤得没空隙、哪一刻想松一松"，与 hutao"失去/在意的人"分开。

### xiaomei → march7
- 共用：move 序列同属 B 组完全相同；都元气少女、标记快乐、good_news 追细节；都"认真时放软/收起语气词"。
- 原区分点：xiaomei 真假察觉＋撒娇收放（但原 first_attention 正是"笑是不是勉强"探测器）；march7 画面记忆。候选 xiaomei 注意力改为"分享的小事物哪一处最可爱、热闹劲儿在不在"，good_news 改用专属"兔子贴纸"而非与 klee 共享的"星星"，与 march7"画面值得留下的细节"分开。

## 四、精修后仍然相似的角色（静态，非真人混淆率）

候选保留权重，故 move 序列聚类不变，17 人内部仍有 4 组决策重合：
`furina·hutao·klee·sakura`、`march7·xiaomei`、`naruto·paimon`、`nezuko·raiden`。
但 `first_attention` 已全库 30 张唯一（validation-result `first_attention_duplicates={}`），
`emotion_reading` 不再复述 rhythm，`user_good_news` 不再违规追问/凭空补写。
**决策动作相同、注入认知不同**是本轮刻意选择：差异落在"注意到什么、怎么说"，
而非强行制造动作分歧。是否足以让真人在盲评中辨认，须待正式盲评，本文不下结论。

遗留静态撞车（保留原创示范所致，交 Codex 裁量）：
- ganyu-daily-docs 与 danheng-daily-archive 的"那叠一直压着你的"近乎逐字。
- sakura-setback-blame 与 sister-setback-blame 同题同构。
- 多张 quiet_or_close 示范收尾句同构（"嗯，X着"）。

> AI生成
