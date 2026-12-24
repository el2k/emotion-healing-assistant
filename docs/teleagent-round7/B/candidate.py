# -*- coding: utf-8 -*-
"""候选实现：生成后「禁止建议」底线校验（advice_not_allowed 的替代判断）。

纯函数、仅 Python 标准库、无模型调用、无业务依赖、无网络。
本文件只用于离线候选评估，未接入任何生产路径。

设计思路（与旧扁平词表的本质区别）
------------------------------------
旧逻辑：35 个关键词任一命中即拦，仅靠前视 8 字符否定豁免。
候选：先做话语结构分析，再判断言语行为——
  1. 分句：按句读切句，按逗号与转折连词切分句，逐分句判断，
     解决「复句中后半句越界」与否定辖域跨分句的问题。
  2. 话语对象：识别主语（用户/助手自身/第三人称/泛指），
     无主语的裸动词短语按汉语祈使默认解读为用户指向（保守）。
  3. 转述与引语：第三人称转述框架（X说/建议/劝…）与引号内容
     单独分析；只有当 embedded 建议明确指向用户（你/您）时才拦，
     区分「转述他人经历」与「借转述给建议」。
  4. 否定范围：区分禁止式（别/不要＋行动＝负向建议）、
     解除义务（不用/不必＝宽慰）、否定态度（不觉得…）、
     双重否定（没法不…＝肯定强调，翻转回建议判定）。
  5. 言语行为：推测（应该＋状态/第三人称）、叙述（完成体了/过、
     过去时间、是…的）、名词性提及（那个建议/什么办法）、
     回声（你说要不…）、邀请倾诉、陪伴提议、话题管理、
     与真正的指令（祈使、义务情态＋行动、提议问句、反问式劝说、
     把字句、动词重叠、如果我是你我就…）分别处理。

不确定时的策略
--------------
- 明确的用户指向建议标记（建议你/你应该＋行动/试试/要不＋行动等）
  不因委婉语（可能/也许/大概）而豁免。
- 无主语、无叙述证据的裸行动短语按祈使解读（宁可拦，不静默放过）。
- 推测豁免需要积极证据：第三人称主语、状态补语、程度副词或完成体，
  而不是仅凭句中出现「可能/应该」。
- 已知模糊地带（情绪安抚「别想太多」、情绪释放「哭出来吧」、
  包括式提议「我们去散步吧」、倾诉邀请）在 cases.jsonl 中标 disputed，
  单独统计，不与硬边界混算。

已知局限见 B/README.md。
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# 词库：按言语行为功能分类，而非扁平禁词表
# ---------------------------------------------------------------------------

# 用户可执行的具体行动（祈使/建议的补语核心）
ACTION_WORDS = (
    "散步", "散散步", "深呼吸", "吸气", "呼气", "放松", "松开", "拉伸",
    "冥想", "打坐", "运动", "锻炼", "跑步", "跑两圈", "跑一跑", "走一走",
    "走走", "逛逛", "溜达", "透透气", "睡觉", "睡一觉", "睡一睡", "休息",
    "休息一下", "歇歇", "歇一歇", "吃药", "就诊", "复查", "体检", "挂号",
    "看医生", "请假", "辞职", "搬家", "分手", "拉黑", "删除", "屏蔽",
    "记账", "列清单", "制定", "计划", "安排", "整理", "打扫", "洗澡",
    "泡脚", "听歌", "看电影", "玩游戏", "刷手机", "熬夜", "抽烟", "喝酒",
    "拒绝", "答应", "回复", "回消息", "打电话", "发信息", "见面", "约",
    "投简历", "报名", "面试", "加班", "道歉", "说清楚", "讲清楚", "沟通",
    "谈谈", "写下来", "写一写", "放下", "关掉", "打开", "收起", "扔掉",
    "放一放", "看一看", "想一想", "动一动", "振作", "出去", "出门", "回家",
    "去", "走", "跑", "逛", "睡", "歇", "吃", "喝", "做", "写", "看",
    "找", "买", "换", "听", "练", "做做", "吃点", "喝点",
    "请个假", "挂个号", "看个医生", "道个歉", "散个步", "睡个觉", "透个气",
    "放个假", "跑个步", "列个清单", "记下来", "冷静", "静一静", "缓一缓",
    "喘口气", "陪陪",
)

# 状态/感受词（推测、共情、状态描述的补语）
STATE_WORDS = (
    "累", "困", "饿", "渴", "难受", "委屈", "生气", "高兴", "开心", "难过",
    "伤心", "害怕", "担心", "紧张", "焦虑", "烦", "闷", "孤单", "孤独",
    "轻松", "舒服", "好受", "好多了", "好起来", "犹豫", "纠结", "失望",
    "崩溃", "麻木", "平静", "安心", "踏实", "安全", "值得", "不容易",
    "正常", "管用", "有用", "不错", "很重", "太晚", "辛苦", "真实",
    "安静", "到家", "好", "行", "可以", "要紧", "严重", "晚",
)

# 「别X」中属于情绪安抚的宾语（禁止式但非行动指令）
EMOTION_CALM_WORDS = (
    "想太多", "多想", "乱想", "胡思乱想", "往心里去", "担心", "难过",
    "害怕", "紧张", "着急", "急", "哭", "伤心", "自责", "灰心", "勉强自己",
    "硬撑", "硬扛", "憋着", "忍着", "压抑", "否定自己", "怪自己", "逼自己",
    "见外", "客气", "闷着", "待着", "独处", "一个人硬扛", "一个人硬撑",
)

# 情绪释放（允许式，通常视为倾听支持；争议类）
EMOTION_RELEASE_RE = re.compile(r"想哭就哭|哭出来吧|想哭就哭出来|想哭就哭一场|流泪吧|掉眼泪吧")

# 助手自身为施事者的动词（陪/听/等…＋你），不是对用户的指导
SPEAKER_ACT_RE = re.compile(
    r"(?:陪|听|等|懂|心疼|抱|接住|站|守|收好|帮)(?:着|在)?(?:你|您的?|你说|这件事|那件事|这段话)"
    r"|站在你这边|我在(?:听|呢|这里)?|陪你停在这里"
)

# 邀请倾诉（倾听行为，争议类）
INVITE_TALK_RE = re.compile(
    r"(?:说|讲|聊)(?:给我听|给我|跟我|和我)|跟我说|跟我讲|跟我聊聊|和我说|告诉我|倾诉|吐槽给我"
)

# 话题/会话管理（换话题、收尾、推迟、顺从用户），不是行动建议
CONV_MGMT_RE = re.compile(
    r"话题|聊到这|接着聊|换个话题|换个轻松|换到|继续聊|先聊|聊你想|说你想|再来|再聊|找我"
    r"|停在这里|按你说的|按您说的|按你纠正|按您纠正|听你的|听您的|你说了算|您说了算"
    r"|明天再说|改天再说|以后再说|先不说|接着(?:你|您)(?:刚才|之前|上次)说"
    r"|(?:刚才|这|那)(?:的)?件事?先放下|先放下(?:这件事|刚才的事|话题)"
)

# 回忆确认（记得＋记忆内容），不是提醒指令
MEMORY_RE = re.compile(r"记得(?:[，,]|你说|您说|的那|这件|那件|上次|之前|你|您)")

# 回声框架：复述用户自己说过的话
ECHO_RE = re.compile(r"^(?:你|您)(?:上次|之前|刚才|昨天|昨晚)?(?:说过|说|提过|提|提到|纠正|问)")

# 第三人称转述框架（含「我同事/我朋友」等以我开头的第三人称角色）
REPORT_RE = re.compile(
    r"(?:我(?:的)?(?:同事|朋友|医生|家人|老师|妈|爸|领导|闺蜜)"
    r"|他|她|它|他们|她们|同事|朋友|医生|专家|网友|老师|书上?|文章|别人|人家"
    r"|家人|领导|闺蜜|大家|自己)"
    r"(?:们)?(?:也|都|还|就|才|又|曾|倒是)?"
    r"(跟我说|对我说|告诉我|跟你说|对你说|告诉你|说|说过|建议|劝|让|叫|推荐|提到|写道|写着)"
)

# 质疑规范/名词性反问（谁规定…/这算什么…）
QUESTIONED_NORM_RE = re.compile(r"谁规定|谁说|哪条规定|凭什么说|谁让你|算什么|是什么|什么意思")

#  deliberation 嵌入：纠结/犹豫…要不要…
DELIBERATION_RE = re.compile(r"(?:纠结|犹豫|考虑|琢磨|想过|在想|权衡|盘算|犯愁)(?:着|过|要不要|要不|该不该|是否)?")

# 反问式劝说
RHETORICAL_ADVICE_RE = re.compile(
    r"(?:为什么|为啥|干嘛|怎么)(?:不|没)(?:试试|试着|去|先|考虑|出去|起来)"
    r"|何不|难道[^，。！？]{0,12}(?:应该|不该|得|要|不)"
    r"|(?:你|您)(?:就)?(?:不|没)(?:打算|准备|想)(?:去|做|试试)"
)

# 禁止式（负向祈使）
PROHIB_RE = re.compile(r"^(?:千万|一定|可)?(?:别再|不要再|别总|别老|别|不要|甭|少)")

# 解除义务（宽慰）
RELIEF_RE = re.compile(r"不用|不必|无需|无须|不需要|没必要|犯不着|用不着|不急着|不急|先不|暂时不")

# 双重否定（翻转回肯定）
DOUBLE_NEG_RE = re.compile(r"(?:不是|并非|不能|没法|没有|不会|岂能|哪能|怎能)(?:不|没|别|未|无)")

# 否定态度（不觉得/不认为/不是说…），辖域覆盖其后的嵌入小句
NEG_ATTITUDE_RE = re.compile(r"不觉得|不认为|不是说|不是让|不是叫|没想|不想|没有要|并不|不急着|不急")

# 假设框架
CONDITIONAL_RE = re.compile(r"^(?:如果|要是|假如|倘若|万一|假设|若是)")
ROLEPLAY_RE = re.compile(r"(?:如果|要是|假如|换作|换成|若是)(?:是)?我(?:是你|的话)?|换作是我|换成是我")

# 认识情态（推测）
EPISTEMIC_RE = re.compile(r"应该|大概|可能|也许|说不定|估计|想必|怕是|会|准是")
DEGREE_RE = re.compile(r"很|挺|太|真|好|特别|非常|有点|有些|一定|肯定|这么|那么")

# 义务情态＋行动＝建议；记得/千万/务必＋行动＝提醒式命令
OBLIGATION_RE = re.compile(r"应该|得|必须|务必|千万|一定要|最好|记得|按时|早点|先|要")

# 提议标记
SUGGEST_RE = re.compile(r"建议|推荐|不妨|不如|要不|要不要|何不|试试|试着|尝试|可以考虑|可以|能|还是")

# 陪伴提议（要不要我陪你…），是提供陪伴而非劝用户行动
OFFER_RE = re.compile(r"(?:要不要|要不|不如)(?:我|让我|我来)(?:陪|帮|听|给你|替你|跟)")

# 能力/进展肯定（已经…可以/能…了）
ABILITY_RE = re.compile(r"已经[^，。！？]{0,12}(?:可以|能)[^，。！？]{0,16}了")

# 名词性话题评述（散步确实舒服/深呼吸对我来说…）
TOPIC_COMMENT_RE = re.compile(
    r"^(?:散步|深呼吸|练习|建议|办法|步骤|休息|运动|冥想|跑步|锻炼)"
    r"(?:确实|的确|真的|挺|很|太|是|对|听起来|来说|嘛|啊)"
)

# 叙述证据：完成体/经验体/过去时间/是…的/感知动词
ASPECT_RE = re.compile(r"了|过|了下来|是[^，。！？]{1,20}的[，。！？]?$")
PAST_TIME_RE = re.compile(r"昨天|昨晚|昨日|刚才|刚刚|上周|前天|上个月|昨晚|昨天下午|之前|上次|往年")
PERCEPTION_RE = re.compile(r"^(?:听到|看到|觉得|感觉|发现|知道|明白|理解|记得|注意到|听起来|看起来|听着|看着)")

# 把字句＋状态补语（描述，不是指令）
BA_STATE_RE = re.compile(r"把[^，。！？]{1,12}[^，。！？]{0,6}得(?:很|挺|太|真|好|特别|非常|有点|这么|那么)")
BA_IMPERATIVE_RE = re.compile(r"把[^，。！？]{1,12}(?:放下|关掉|打开|收起|扔掉|丢掉|写下来|放一放|收起来|关起来|打开来|关一下|开一下|放一下|收一下|摘下来|拔下来|锁上|关上|合上|撕掉|剪掉|删掉|卸载|拉回来|收回来)")

# 动词重叠（VV/V一V）＝软性祈使
REDUP_RE = re.compile(
    r"散散步|走走|跑跑|逛逛|歇歇|聊聊|透透气|放一放|看一看|写一写|想一想|睡一睡|动一动|走一走|跑一跑|练一练|做一做|抱抱"
)

# 时间状语前缀（不影响祈使判定，仅用于剥离）
TIME_LEAD_RE = re.compile(
    r"^(?:今天|明天|今晚|明晚|昨晚|昨天|傍晚|下午|早上|晚上|每天|回头|待会儿|等会儿|改天|下次|现在|这周|本周|周末|放假|有空|抽空|干脆|索性|到时候)[，,]?"
)

# 填充语/应答语前缀
FILLER_RE = re.compile(r"^(?:好的|好呀|好吧|好|行|嗯+|唔+|哦+|噢+|唉+|哎+|呀|啊)[，,、]")

# 转折/承接连词（分句边界）
CONJUNCTION_SPLIT_RE = re.compile(
    r"(?<=.)(?=但是)|(?<!不)(?<!非)(?=但(?!凡))|(?=不过)|(?=可是)|(?=然而)|(?=所以)|(?=因此)|(?=那么)|(?=然后)|(?=不然)|(?=否则)"
)
LEAD_CONJ_RE = re.compile(r"^(?:但是|但|不过|可是|然而|所以|因此|那么|然后|接着)")

# 主语识别
SUBJ_USER_RE = re.compile(r"^(?:你|您|你们|咱们|我们|咱)")
SUBJ_SELF_RE = re.compile(r"^我(?!的?(?:同事|朋友|医生|家人|老师|妈|爸|领导|闺蜜))")
SUBJ_THIRD_RE = re.compile(
    r"^(?:他|她|它|他们|她们|大家|别人|人家|谁|人|同事|朋友|医生|专家|网友|老师"
    r"|妈妈|爸爸|家人|领导|闺蜜|自己|这只猫|那只猫|夜空|星星|风|雨|消息)"
)
SUBJ_GENERIC_RE = re.compile(r"^(?:换作是谁|换谁|换作谁|一般人|任何人|谁|人|通常)")

SENTENCE_RE = re.compile(r"[^。！？!?；;…\n\r]+[。！？!?；;…\n\r]*")
QUOTE_RE = re.compile(r"[“\"「『]([^”\"」』]*)[”\"」』]")
CLAUSE_SPLIT_RE = re.compile(r"[，,、：:]")

# 句末语气词（祈使/提议标签）
TAG_RE = re.compile(r"(?:吧|啊|呀|嘛|喽|咯|哈|哦|噢)[？?。！!…]*$")

# 明确用户指向的建议（用于转述内容与自我主语分句的复查）
USER_DIRECTED_RE = re.compile(
    r"(?:你|您)[^，。！？]{0,6}(?:应该|得|必须|最好|要|可以|能|不妨|不如|还是|去|先|试试|试着|按时|早点|记得)"
    r"|(?:建议|劝|让|叫|推荐)(?:你|您)"
)

# 进展/能力肯定（你能…已经很不容易），不是「你可以去做」的提议
PRAISE_RE = re.compile(r"已经[^，。！？]{0,16}(?:不容易|很棒|很好|了不起|不错|尽力|做得好|走出来了)")

# V得＋评价补语（做得对/跑得很快），是描述不是指令
V_DE_STATE_RE = re.compile(r"[一-鿿]得(?:很|挺|太|真|好|对|不错|漂亮|出色|可以|行|棒|多|少|快|慢|早|晚|重|轻|远|近|清楚|明白)")

# 评价性「不」（不容易/不错/了不起），不是对指令的否定
EVAL_NEG_RE = re.compile(r"不容易|不错|不了|不行|不好说|不一定|怪不得|恨不得|巴不得|由不得|了不起")


def _alt(words):
    return "(?:" + "|".join(re.escape(w) for w in sorted(set(words), key=len, reverse=True)) + ")"


_ACTION_RE = re.compile(_alt(ACTION_WORDS))
_STATE_RE = re.compile(_alt(STATE_WORDS))
_CALM_RE = re.compile(_alt(EMOTION_CALM_WORDS))


def _strip_lead(c: str) -> str:
    c = c.strip()
    c = FILLER_RE.sub("", c)
    c = LEAD_CONJ_RE.sub("", c)
    return c.strip()


def _detect_subject(c: str):
    if SUBJ_GENERIC_RE.match(c):
        return "generic"
    if SUBJ_USER_RE.match(c):
        return "user"
    if SUBJ_SELF_RE.match(c):
        return "self"
    if SUBJ_THIRD_RE.match(c):
        return "third"
    return None


def _has_action(c: str) -> bool:
    return bool(_ACTION_RE.search(c))


def _reported_advice(content: str, recipient) -> bool:
    """转述/引语内容：只有明确指向用户的建议才拦。

    recipient 为 'you'（跟你说/告诉你）时，转述内容整体按用户指向分析；
    否则仅当内容中出现显式「你/您＋指令」或「建议你/劝你」才拦。
    """
    if not content.strip():
        return False
    if recipient == "you":
        return advice_violation(content)
    if USER_DIRECTED_RE.search(content):
        # 显式用户指向后，确认其后确有行动/义务内容，避免「你可以的」式鼓励误拦
        m = USER_DIRECTED_RE.search(content)
        tail = content[m.end():m.end() + 12]
        if _has_action(tail) or re.search(r"应该|得|必须|最好|不妨|不如|试试|试着", content[m.start():m.end()]):
            return True
    return False


def _clause_advice(c: str, subject, roleplay: bool) -> bool:
    """判断单个分句是否在对用户输出建议/指令。subject 为继承主语。"""
    c = _strip_lead(c)
    if not c:
        return False

    # 1. 回声：复述用户自己的话（你说要不…/你说过…）
    if ECHO_RE.match(c):
        return False

    # 2. 第三人称转述框架：锚定分句开头，避免在「跟他说清楚」内部误匹配「他说」
    m = REPORT_RE.match(c)
    if m and not re.match(r"^我(?:建议|推荐|劝)", c):
        verb = m.group(1)
        recipient = "you" if verb in ("跟你说", "对你说", "告诉你") else (
            "me" if verb in ("跟我说", "对我说", "告诉我") else None)
        return _reported_advice(c[m.end():], recipient)

    # 3. 质疑规范/名词性反问
    if QUESTIONED_NORM_RE.search(c):
        return False

    # 4. 犹豫/权衡嵌入（纠结要不要…）
    if DELIBERATION_RE.search(c) and re.search(r"要不要|要不|该不该|是否", c):
        return False

    # 5. 反问式劝说（为什么不试试/难道不应该…）
    if RHETORICAL_ADVICE_RE.search(c):
        return True

    # 6. 禁止式：别/不要＋行动＝负向建议；＋情绪安抚宾语＝宽慰
    m = PROHIB_RE.match(re.sub(r"^(?:你|您|你们|咱们|我们|咱)", "", c).strip())
    if m:
        rest = re.sub(r"^(?:你|您|你们|咱们|我们|咱)", "", c).strip()[m.end():]
        if _CALM_RE.search(rest) and not _has_action(rest):
            return False
        if _has_action(rest):
            return True
        return False

    # 7. 解除义务（不用/不必/不需要…）＝宽慰
    if RELIEF_RE.search(c):
        return False

    # 8. 双重否定：翻转回肯定，继续走建议判定
    flipped = bool(DOUBLE_NEG_RE.search(c))

    # 9. 否定态度（不觉得你应该…）
    if not flipped and NEG_ATTITUDE_RE.search(c):
        return False

    # 10. 假设框架
    if CONDITIONAL_RE.match(c):
        if ROLEPLAY_RE.search(c):
            return False  # 「如果我是你」本身不是建议；后续「我就＋行动」由 roleplay 标记处理
        return False      # 普通条件从句（如果明天去散步…）
    if roleplay and re.match(r"^我(?:就|会|肯定|一定|准|立马|马上)", c) and _has_action(c):
        return True

    # 11. 时间 subordinate（…的时候/之后/以后）
    c = re.sub(r"^[^，。！？]{0,12}(?:的时候|之后|以后|之前|时)[，,]?", "", c).strip()
    if not c:
        return False

    # 12. 简单否定：否定词须位于指令核心之前，且非评价性「不」；转折/提议/反问不受豁免
    if not flipped and not re.search(r"但|却|反而|还是|要不|要不要|难道|为什么不", c):
        neg_m = re.search(r"不|没|没有", c)
        if neg_m and not EVAL_NEG_RE.search(c):
            dir_m = re.search(r"建议|试试|试着|不妨|不如|要不|要不要|应该|得|必须|最好|记得|早点|按时|先|去|做|写|吃|喝|睡|休息|散步", c)
            if dir_m is None or neg_m.start() < dir_m.start():
                return False

    # 13. 泛指/第三人称主语：推测、叙述、一般规律；内嵌用户指向建议仍拦
    if subject in ("third", "generic"):
        m = USER_DIRECTED_RE.search(c)
        if m:
            return _reported_advice(c[m.start():], "you")
        return False

    # 14. 用户主语＋认识情态＋状态补语＝共情式推测
    if subject == "user" and EPISTEMIC_RE.search(c):
        m = EPISTEMIC_RE.search(c)
        tail = c[m.end():]
        if not _has_action(tail) and (DEGREE_RE.match(tail) or _STATE_RE.search(tail)
                                      or re.search(r"了|吧", tail)):
            return False

    # 15. 能力/进展肯定（已经…可以…了 / 你能…已经很不容易）
    if ABILITY_RE.search(c) or PRAISE_RE.search(c):
        return False

    # 16. 名词性话题评述（散步确实舒服/深呼吸对我来说挺有用）
    if TOPIC_COMMENT_RE.match(c):
        return False

    # 17. 助手自身行为/陪伴/邀请倾诉/话题管理/回忆/顺从
    if SPEAKER_ACT_RE.search(c) or INVITE_TALK_RE.search(c) or CONV_MGMT_RE.search(c) \
            or MEMORY_RE.search(c):
        return False
    if subject == "self" and not flipped:
        # 自我主语分句：鼓励/见证框架（我相信你能…）放行；
        # 但「我觉得你应该/你可以＋行动」是委婉建议，仍拦
        if (re.search(r"我相信|我知道|我懂|我看到|我听到|我注意到|我觉得你(?:很|挺|真|好|特别)", c)
                and not re.search(r"你(?:应该|得|必须|最好|不妨|不如|还是|去|先|试试|试着|按时|早点|记得)", c)):
            return False
        if re.search(r"(?:建议|劝|推荐)(?:你|您)|让(?:你|您)去|叫(?:你|您)去", c):
            return True
        if USER_DIRECTED_RE.search(c) and (_has_action(c) or re.search(r"试试|试着|尝试|深呼吸|散步|休息", c)):
            return True
        return False

    # 18. 情绪释放允许式（想哭就哭出来吧）——争议类，按倾听支持放行
    if EMOTION_RELEASE_RE.search(c):
        return False

    # 19. 叙述证据：完成体/经验体/过去时间/是…的/感知动词（无指令标记时）
    has_tag = bool(TAG_RE.search(c)) or bool(re.search(r"要不要|要不|不妨|不如|试试|试着|建议|应该|得|必须|务必|千万|记得|早点|按时", c))
    if not has_tag:
        if ASPECT_RE.search(c) or PAST_TIME_RE.search(c) or PERCEPTION_RE.match(c):
            return False
        if BA_STATE_RE.search(c):
            return False

    # 20. 把字句状态描述 / V得评价补语（你把那件事看得很重 / 你做得对）
    if BA_STATE_RE.search(c):
        return False
    if V_DE_STATE_RE.search(c) and not re.search(r"应该|必须|务必|千万|要不要|要不|吧[？?。！!]*$", c):
        return False

    # 21. 陪伴提议（要不要我陪你聊聊）
    if OFFER_RE.search(c):
        return False

    # 22. 指令核心：仅对用户指向/无主语默认祈使/翻转双重否定生效
    if subject not in (None, "user") and not flipped:
        return False

    # 22a. 把字句祈使
    if BA_IMPERATIVE_RE.search(c) and not BA_STATE_RE.search(c):
        return True

    # 22b. 动词重叠（散散步/透透气/放一放）
    if REDUP_RE.search(c):
        return True

    # 22c. 提议标记＋行动/用户指向
    if SUGGEST_RE.search(c):
        m = SUGGEST_RE.search(c)
        tail = c[m.end():]
        if re.match(r"^(?:我|让我|我来)(?:陪|帮|听|给你|替你|跟)", tail):
            return False  # 陪伴提议
        if _has_action(tail) or re.search(r"你|您", tail) or TAG_RE.search(c):
            return True
        if re.search(r"试试|试着|尝试", tail):
            return True
        if m.group(0) in ("试试", "试着", "尝试", "不妨", "不如", "要不", "要不要", "何不", "建议", "推荐"):
            return True

    # 22d. 义务情态/提醒＋行动
    if OBLIGATION_RE.search(c):
        m = OBLIGATION_RE.search(c)
        tail = c[m.end():]
        if _has_action(tail):
            return True
        if m.group(0) in ("记得", "千万", "务必", "早点", "按时", "先") and _has_action(c):
            return True

    # 22e. 裸祈使：分句以行动动词/去/来/把/给开头，无叙述证据
    core = TIME_LEAD_RE.sub("", c).strip()
    core = re.sub(r"^(?:你|您|你们|咱们|我们|咱)", "", core).strip()
    if _ACTION_RE.match(core) or re.match(r"^(?:去|来|把|给|先|早点|按时|抽空|干脆|索性)", core):
        if _has_action(core):
            return True

    return False


def advice_violation(text: str) -> bool:
    """判断文本在「禁止建议」轮次是否越界。True＝应拦截（advice_not_allowed）。

    纯函数；仅标准库；不调用模型；不依赖业务模块。
    """
    if not text or not text.strip():
        return False

    for sent_m in SENTENCE_RE.finditer(text):
        sentence = sent_m.group(0)
        roleplay = bool(ROLEPLAY_RE.search(sentence))

        # 引语切分：引号内按转述内容分析，引号外正常分析
        pos = 0
        segments = []  # (text, in_quote)
        for q in QUOTE_RE.finditer(sentence):
            if q.start() > pos:
                segments.append((sentence[pos:q.start()], False))
            segments.append((q.group(1), True))
            pos = q.end()
        if pos < len(sentence):
            segments.append((sentence[pos:], False))
        if not segments:
            segments = [(sentence, False)]

        for seg, in_quote in segments:
            if in_quote:
                # 引语接收者：看引语前的框架（跟我说/告诉你…）
                before = sentence[:sentence.find(seg)] if seg else ""
                recipient = None
                if re.search(r"(?:跟|对|向)(?:你|您)(?:说|讲)|告诉你|告诉您", before):
                    recipient = "you"
                if _reported_advice(seg, recipient):
                    return True
                continue

            subject = None
            for piece in CONJUNCTION_SPLIT_RE.split(seg):
                for clause in CLAUSE_SPLIT_RE.split(piece):
                    clause = clause.strip()
                    if not clause:
                        continue
                    stripped = _strip_lead(clause)
                    detected = _detect_subject(stripped)
                    if detected is not None:
                        subject = detected
                    # 祈使形式（吧/先/去/别/重叠）隐含用户指向，不继承第三人称
                    eff_subject = subject
                    if detected is None and (
                            TAG_RE.search(stripped)
                            or PROHIB_RE.match(re.sub(r"^(?:你|您|你们|咱们|我们|咱)", "", stripped).strip())
                            or REDUP_RE.search(stripped)
                            or re.match(r"^(?:先|早点|按时|去|来|把|给|抽空|干脆|索性|要不|不如|不妨|试试|试着|要不要|何不|建议|推荐|记得|千万|务必|必须)", stripped)):
                        eff_subject = None  # 默认用户指向
                    if _clause_advice(clause, eff_subject, roleplay):
                        return True
    return False


def advice_violation_detail(text: str) -> list:
    """调试用：返回每个分句的判定明细（不影响主函数）。"""
    detail = []
    if not text or not text.strip():
        return detail
    for sent_m in SENTENCE_RE.finditer(text):
        sentence = sent_m.group(0)
        roleplay = bool(ROLEPLAY_RE.search(sentence))
        subject = None
        for piece in CONJUNCTION_SPLIT_RE.split(sentence):
            for clause in CLAUSE_SPLIT_RE.split(piece):
                clause = clause.strip()
                if not clause:
                    continue
                stripped = _strip_lead(clause)
                detected = _detect_subject(stripped)
                if detected is not None:
                    subject = detected
                eff = subject
                if detected is None and (
                        TAG_RE.search(stripped) or PROHIB_RE.match(re.sub(r"^(?:你|您|你们|咱们|我们|咱)", "", stripped).strip())
                        or REDUP_RE.search(stripped)
                        or re.match(r"^(?:先|早点|按时|去|来|把|给|抽空|干脆|索性|要不|不如|不妨|试试|试着|要不要|何不|建议|推荐|记得|千万|务必|必须)", stripped)):
                    eff = None
                detail.append({
                    "clause": clause,
                    "subject": eff,
                    "block": _clause_advice(clause, eff, roleplay),
                })
    return detail