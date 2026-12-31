# -*- coding: utf-8 -*-
"""本地确定性语义规则层（零模型调用，离线可用）。

定位：语义理解的"保底引擎"。只做高置信度的结构化信号检测：
- 引述剥离、事件主体（本人/他人/引用/虚构）、事件骨架与否定
- 明确意愿（建议/追问/安静/话题），含否定、双重否定、同句改口、最后意愿优先
- 12 类沟通意图的优先级判定
- 反讽/自嘲/强颜欢笑/混合情绪的修辞信号（全部按推测处理）
- 上下文关系（延续/补充/纠正/转折/新话题）与焦点转移
- 保守的事实抽取（只取用户亲口说出的陈述句原文）

刻意不做的事：不生成回复、不授权建议/工具/记忆写入、不猜测未说出的细节。
危机词表复用 emotion.lexicon.HIGH_RISK_WORDS（单一来源），本层不清除危机信号。
"""
from __future__ import annotations

import re

from ...emotion import rule_engine
from ...emotion.lexicon import EMOTION_WORDS, HIGH_RISK_WORDS

# ---------------------------------------------------------------- 基础工具

_QUOTE_RE = re.compile(r"[“「『‘\"]([^”」』’\"]*)[”」』’\"]")
_CLAUSE_SEP = re.compile(r"[，。！？；,!?;\n]+")


def mask_quotes(text: str) -> tuple[str, list[str]]:
    """把引述内容替换为等长逗号占位（保留位置），返回 (遮蔽文本, 引用内容列表)。

    引述里的求助/拒绝不是用户本人的当前意愿。
    """
    quotes = _QUOTE_RE.findall(text or "")
    masked = _QUOTE_RE.sub(lambda m: "，" * len(m.group(0)), text or "")
    return masked, quotes


def clause_spans(text: str) -> list[tuple[int, int, str]]:
    """分句并保留位置：[(start, end, clause_text)]。"""
    spans, start = [], 0
    for m in _CLAUSE_SEP.finditer(text):
        if m.start() > start:
            spans.append((start, m.start(), text[start:m.start()]))
        start = m.end()
    if start < len(text):
        spans.append((start, len(text), text[start:]))
    return spans


# ---------------------------------------------------------------- 主体识别

_OTHER_NOUNS = ("朋友", "同事", "领导", "主管", "老板", "老师", "同学", "同桌", "室友",
                "家人", "父母", "爸爸", "妈妈", "客户", "闺蜜", "对方", "别人",
                "恋人", "伴侣", "男朋友", "女朋友", "儿子", "女儿", "孩子")
_POSSESSIVE_RE = re.compile(
    r"我(?:的)?(?:(?:小学|初中|高中|大学|研究生)(?:时的)?)?(" + "|".join(_OTHER_NOUNS) + r"|爸|妈|哥|姐|弟|妹|对象)")
_OTHER_RE = re.compile(r"(?<![其吉])他|她|" + "|".join(_OTHER_NOUNS))
# 他人施事 + 动词 + 我 → 经历者是用户本人（"领导又骂我了"）
_PASSIVE_SELF_RE = re.compile(
    r"(" + "|".join(_OTHER_NOUNS) + r"|他|她)[^，。！？]{0,8}?"
    r"(?:骂|说|批|怼|怪|怨|夸|表扬|批评|指责|凶|吼|欺负|误解|否定|忽视)[了过]?我")
_FICTION_RE = re.compile(r"小说|故事里|剧里|电影里|游戏里|虚构|我写的(?:故事|小说)")
_HYPOTHETICAL_RE = re.compile(r"假如|假设|如果|要是|万一|梦见|梦到|想象中")


# 伴随/对象位置的"我"（和我/跟我/给我…）不是主语
_OBLIQUE_WO_RE = re.compile(r"[和跟同对给帮陪向让请约找问骂说夸批被]我")


def _subject_wo_pos(clause: str) -> int:
    """第一个作为主语的"我"的位置；伴随/对象用法跳过。"""
    start = 0
    while True:
        pos = clause.find("我", start)
        if pos < 0:
            return -1
        if pos == 0 or not _OBLIQUE_WO_RE.search(clause[pos - 1:pos + 1]):
            return pos
        start = pos + 1


def clause_subject(clause: str) -> tuple[str, str, str | None]:
    """单句经历者：(kind, label, actor)。kind ∈ self/other/unknown。"""
    passive = _PASSIVE_SELF_RE.search(clause)
    if passive:
        return "self", "用户本人", passive.group(1)
    possessive = _POSSESSIVE_RE.search(clause)
    if possessive:
        return "other", possessive.group(1), None
    other = _OTHER_RE.search(clause)
    my_pos = _subject_wo_pos(clause)
    if other and (my_pos < 0 or other.start() < my_pos):
        label = other.group(0)
        return "other", ("对方" if label in ("他", "她") else label), None
    if my_pos >= 0:
        return "self", "用户本人", None
    return "unknown", "", None


# ---------------------------------------------------------------- 意愿检测

# Keep character offsets so the policy and semantic parser can compare the
# positions of later corrections. Don't mask a user's own request about a friend.
_REPORTED_WILL = re.compile(
    r"(?:我(?:的)?)?(?:他|她|" + "|".join(_OTHER_NOUNS) + r")"
    r"(?:跟我说|对我说|告诉我|说|问我|问|叫我|让我|表示|觉得|希望)?[：: ]*"
    r"(?:他|她)?(?:现在|也|暂时|根本|先)?"
    r"(?:不?想听|不?需要|不想说话|想静|想安静|别问|别再问|别说话|别给|不要问|不要给|怎么办|该怎么办|可以问)")
_USER_RESUMES = re.compile(r"(?:可是|但是|不过|可|但|而)?我(?:现在|却|倒|还|也)?(?:想|不想|需要|希望|要|该|能|可以)")
_REPORTED_OPINION = re.compile(
    r"(?:他|她|爸|妈|哥|姐|家里人|" + "|".join(_OTHER_NOUNS) + r")"
    r"(?:(?:跟我|对我)?说|觉得|认为|劝|建议|要求|非要|坚持|希望)[：: ]*我(?:应?该|得|必须|最好)")


def reports_opinion(text):
    """A third party's recommendation, with no follow-up question from the user."""
    m = _REPORTED_OPINION.search(text)
    if not m:
        return False
    return not re.search(r"[?？]|吗[。！! ]*$|你(?:觉得|说|看|认为)|怎么办|怎么做|帮我|我该不该|我想问", text[m.end():])


def asks_definition(text):
    # Match the question outside a quoted term, never a quoted question.
    explicit_suffix = re.search(r"(?:是什么意思|指的是什么|怎么定义|的定义是什么)(?:呢|啊|呀)?[？?。！! ]*$", text)
    # Require the question itself outside quotes, not just the named term.
    term = r"(?:[\w· -]{2,18}|，{3,20})"
    direct = re.fullmatch(
        rf"\s*(?:请问|我想知道|想问一下|能解释一下)?[，, ]?(?:什么是{term}|{term}是什么)(?:呢|啊|呀)?[？?。！! ]*",
        text)
    if not explicit_suffix and (not direct or re.search(
            r"你|我(?:的|们|是)|为什么|怎么|到底|关系|原因|感觉|意思是|说|问了|问道|猜|明白|记得|忘了", text)):
        return False
    return not re.search(r"他|她|别人|同事问|朋友问|问我|我问|跟我说|让我|你说|你这|凭什么|到底|不知道", text)


def asks_method(text):
    """Direct how-to questions that do not contain an explicit advice verb."""
    if re.search(r"(?:都|也)(?:不|没|无)|都一样|都错|也学不会", text):
        return False
    # A question may follow a separate description of the problem. Allow
    # named task subjects, but not arbitrary prefixes such as "他教我".
    # A short feeling after an explicit question does not cancel it.
    question = re.sub(r"([？?])\s*我(?:现在|真的)?(?:很|有点|特别|好|太)(?:焦虑|紧张|慌|担心)(?:了)?[。！! ]*$",
                      r"\1", text)
    last = re.split(r"[，,。！!；;\n]", question.rstrip("。！! "))[-1].strip()
    if re.fullmatch(
            r"(?:请问|我想知道|想问一下)?(?:我|面试|考试|报告|论文|项目|任务|这件事|临时加班|临时加活|加班|心情日记|三栏日记|情绪日记)?(?:该|应该)?"
            r"(?:(?:怎么|怎样)(?:开始|准备|停下|分清|分辨|理清|表达|婉拒|拒绝|下笔|拆分|安排|"
            r"跟\w{1,10}约定|(?:和|跟|与)\w{1,10}和好)[\w ·-]{0,26}|"
            r"(?:怎么|怎样)(?:跟|和|与)\w{1,8}(?:谈|沟通|商量)(?:呢|比较好)?|"
            r"准备(?:些|点)?什么(?:呢|才好)?)[？?]*", last
    ) and not re.search(
            r"问我|问过|问了|问道|问的是|跟我说|别人说|他问|她问|朋友问|同事问|"
            r"不想知道|只想倾诉|只想说说|只想吐槽|只想被听", text):
        return True
    return bool(re.fullmatch(
        r"\s*(?:请问|我想知道|想问一下)?[，, ]?(?:怎么(?:练习|练|使用|做|写|记录|陪伴|安慰|缓解|应对|拒绝)"
        r"[\w ·-]{2,26}|什么时候(?:需要|应该)(?:寻求)?(?:专业帮助|心理咨询|就医))"
        r"(?:呢|啊|呀)?[？?。！! ]*", text))


# A reported action can contain exactly the same verb as an imperative.
# Mask the request cue only, keeping the original clause for event extraction.
_ASSISTANCE = re.compile(r"教我(?:怎么|怎样|如何)?|帮我(?:写一句|想一句|分析|理清|润色|解决|看看|写|改|选|拟|想|找|讲|把)")
_HELPER = re.compile(
    r"(?:(?<![其吉])他|她|" + "|".join(_OTHER_NOUNS) + r")"
    r"(?:[\u4e00-\u9fff]{2,3}(?=正?在|一直|已经|主动|愿意|答应))?"
    r"(?:最近|之前|昨天|今天|刚|一直|正在|已经|还|又|也|在|主动|愿意|答应)*$")
_DIRECT_ADDRESS = re.compile(r"你|您|请|麻烦|能不能|可不可以|能否|可以|希望|需要|想让|不要|不用|别")


def _reported_help_spans(clause):
    for cue in _ASSISTANCE.finditer(clause):
        prefix = clause[:cue.start()]
        actor = _HELPER.search(prefix, max(0, len(prefix) - 28))
        if actor and not _DIRECT_ADDRESS.search(actor.group()):
            yield cue.span()


def reports_help(masked):
    return any(any(_reported_help_spans(c)) for _, _, c in clause_spans(masked))


def mask_reported_wills(masked: str) -> str:
    # Keep a negated request for quiet out of both legacy preference scans.
    masked = re.sub(r"(?:不是|并非|并不|没有)(?:真的|要|再)?(?:想|需要)(?:自己|一个人)?(?:静一静|静静|安静)",
                    lambda m: "，" * len(m[0]), masked)
    # "怎么做都不对" reports frustration. Mask only the apparent request,
    # leaving a later actual question in the same turn eligible.
    masked = re.sub(r"怎么(?=(?:做|说|问|写|安慰|回复|处理|开口|练习)(?:都不|都没|也不|也没|都错|都一样))",
                    "，，", masked)
    parts = list(masked)
    for start, _, clause in clause_spans(masked):
        for left, right in _reported_help_spans(clause):
            parts[start + left:start + right] = "，" * (right - left)
        match = _REPORTED_WILL.search(clause)
        if not match:
            continue
        own = _USER_RESUMES.search(clause, match.end())
        stop = own.start() if own else len(clause)
        parts[start + match.start():start + stop] = "，" * (stop - match.start())
    return "".join(parts)


# Keep nested question words inside a declined task in the same span in
# both the semantic and the legacy preference scans. Stop at a new request.
DECLINED_TASK = (
    r"(?:别|不用|不要|不需要)(?:再|你)?(?:教我|告诉我|劝我|替我|帮我)"
    r"(?:(?!但|不过|可是|改成|还是请|请你|你帮我)[^，。！？,!?；;\n])*"
)
_ADVICE_DECLINE = (
    DECLINED_TASK,
    r"(?:别|不用|不要|不需要|先别)(?:再|你|给我|跟我|替我)?[^，。！？,!?]{0,4}(?:建议|支招|办法|方案|主意)",
    r"(?:别|不用|不要|不需要)(?:再|你)?(?:教我|劝我|帮我(?:写|拟|改|选|分析|想|找)|告诉我怎么)",
    r"不想听[^，。！？,!?]{0,6}(?:建议|办法|方案|道理)",
    r"(?:只想|就想|先)(?:吐槽|说说|抱怨|骂两句)",
    r"先听我说|听我说就好|听我说完|先让我说",
    r"不想知道怎么办|不想听怎么办",
)
_ADVICE_ALLOW = (
    r"(?<!别)(?<!不要)(?<!不用)帮我把[^。！？!?]{1,60}?(?:写成|改成|整理成|总结成|润色成)",
    r"帮我(?:分析|理清|想想|想|写|改|选|拟|润色|出|看看|解决)",
    r"(?:可以|能不能|能否)?(?:帮我|给我|替我)(?:分析|想|写|出|提|找|选|拟|讲)",
    r"想听(?:你的)?(?:建议|办法|方案)|愿意听(?:建议|办法)",
    r"(?:给我|来点|提点|出个|有什么)(?:建议|办法|主意|方案)",
    r"怎么办|怎么(?:安慰|处理|应对|回复|说|问|提|开口|解决|做|搞|弄)",
    r"如何(?:安慰|处理|应对|回复|开口|解决|是好|办)",
    r"教我|请教|指点",
    r"想知道怎么|想知道该",
    r"给我一句|写一句|给我写|帮我想一句",
    r"有没有(?:什么)?(?:办法|建议|主意)",
    r"你觉得(?:我)?(?:该|应该|怎么)",
)
_DOUBLE_NEG_ADVICE = (
    r"并不是不想听建议", r"不是不需要建议", r"并非不想听建议", r"不是不想听建议",
)
_QUESTION_DECLINE = (
    r"(?:别|不要|不用|不想)(?:再|你)?(?:问我|追问|反问|问)",
    r"不用回答|先让我说",
)
_QUESTION_ALLOW = (r"你可以问", r"你问吧", r"问我吧", r"随便问", r"可以问我")
_SILENCE = (
    r"^\s*(?:请|麻烦你)?让我(?:自己|一个人)?(?:安静一会儿?|静一静|静一会儿?)(?:吧|好吗)?[。！!？?\s]*$",
    r"(?<!不)(?:想|想要|需要)(?:再)?(?:安静|静一静|静静|一个人待着|安静一会儿|静一会)",
    r"让我静", r"别说话", r"不用说话", r"不想说话",
)
_SILENCE_DOUBLE_NEG = re.compile(r"(?:不是|并非|没有)不想(?:说话|安静)")
_TOPIC_SWITCH = (r"换个话题", r"换话题", r"聊点别的", r"换个别的聊")
_TOPIC_REFUSE = (r"不想聊这个", r"不想说这个", r"不说这个了", r"别聊这个",
                 r"别提这个", r"不说这事了")
_CLOSE = re.compile(r"先聊到这|不想聊了|结束聊天|下次再聊|今天先这样|不用回答了|晚安|先这样吧|拜拜|再见")
_CORRECTION_RE = re.compile(
    r"不是([^，,。；;]{1,24})[，,]\s*是([^。！!，,；;]{1,30})")
_REPAIR_RE = re.compile(
    r"(?:我|刚刚?|刚才)?说错了|更正一下|纠正一下|你(?:误会|理解错|听错|搞错|弄错)了|"
    r"我(?:说的)?(?:反讽|说反话)|你理解错了")


def user_corrects_self(text):
    """Only explicit first-person retractions in unquoted clauses."""
    if re.search(r"你(?:理解|说|记|听|搞|弄)错|你误会", text):
        return False
    own = r"(?:^|[，。！？,!?；;\s])(?:是|其实)?我(?:刚才|刚刚|刚|之前)?"
    return bool(re.search(own + r"(?:(?:说|写|记|打)错|(?:记|说)岔|记反|记混)了(?=$|[，。！,!；;：:\s])", text)
                or (re.search(r"(?:^|[，。！？,!?；;\s])(?:刚才|刚刚|刚|之前)?(?:说|写|记|打)错了", text)
                    and re.search(own + r"(?:记|搞|弄)混了", text)))


def _collect_spans(text: str, patterns) -> list[tuple[int, int, str]]:
    out = []
    for pattern in patterns:
        for m in re.finditer(pattern, text):
            out.append((m.start(), m.end(), m.group(0)))
    return out


def _last_explicit(text: str, allow, decline, double_neg=()):
    """最后意愿优先；否定范围内的嵌套命中不生效；双重否定按允许计。

    返回 (最终值|None, 位置, 命中片段, 全部事件[(pos, value, snippet)])。
    """
    dn_spans = _collect_spans(text, double_neg)
    masked = text
    for start, end, _ in sorted(dn_spans, reverse=True):
        masked = masked[:start] + "，" * (end - start) + masked[end:]
    decline_spans = _collect_spans(masked, decline)
    allow_spans = []
    for start, end, snippet in _collect_spans(text, allow):
        if any(ds <= start and end <= de for ds, de, _ in decline_spans):
            continue
        allow_spans.append((start, end, snippet))
    events = [(s, "declined", t) for s, _, t in decline_spans]
    events += [(s, "allowed", t) for s, _, t in allow_spans]
    events += [(s, "allowed", t) for s, _, t in dn_spans]
    if not events:
        return None, -1, "", []
    events.sort(key=lambda e: e[0])
    pos, value, snippet = events[-1]
    return value, pos, snippet, events


def extract_wills(masked: str) -> dict:
    """在引述已遮蔽的文本上提取用户明确意愿。"""
    masked = mask_reported_wills(masked)
    advice, advice_pos, advice_text, advice_events = _last_explicit(
        masked, _ADVICE_ALLOW, _ADVICE_DECLINE, _DOUBLE_NEG_ADVICE)
    question, question_pos, question_text, question_events = _last_explicit(
        masked, _QUESTION_ALLOW, _QUESTION_DECLINE)

    # 安静请求：必须是用户本人的意愿（"他不想说话"不是），且排除双重否定
    silence, silence_pos, silence_text = False, -1, ""
    spans = clause_spans(masked)
    for start, end, snippet in _collect_spans(masked, _SILENCE):
        prefix = masked[max(0, start - 8):start]
        if (_SILENCE_DOUBLE_NEG.search(prefix + snippet)
                or re.search(r"(?:不是|并非|并不|没有|不想|不需要)(?:真的|要|再)?$", prefix)):
            continue
        clause = next((c for s, e, c in spans if s <= start < e), "")
        kind, _, _ = clause_subject(clause)
        if kind == "other":
            continue
        silence, silence_pos, silence_text = True, start, snippet
        break

    switch_spans = _collect_spans(masked, _TOPIC_SWITCH)
    refuse_spans = _collect_spans(masked, _TOPIC_REFUSE)
    is_switch = bool(switch_spans)
    topic_refused = bool(refuse_spans) and not is_switch

    # 结束聊天：排除他人主语与否定前缀（"他没跟我说晚安"不是结束）
    is_close = False
    for m in _CLOSE.finditer(masked):
        prefix = masked[max(0, m.start() - 10):m.start()]
        if re.search(r"没|没有|未|不是|他|她|对方|别人", prefix):
            continue
        is_close = True
        break

    correction = None
    cm = correction_match(masked)
    if cm:
        correction = {"from": cm.group(1).strip(), "to": cm.group(2).strip()}
    is_repair = bool(correction) or bool(_REPAIR_RE.search(masked)) or user_corrects_self(masked)

    return {
        "advice": advice, "advice_pos": advice_pos, "advice_text": advice_text,
        "advice_events": advice_events,
        "question": question, "question_pos": question_pos,
        "question_text": question_text, "question_events": question_events,
        "silence": silence, "silence_pos": silence_pos, "silence_text": silence_text,
        "switch": is_switch, "switch_pos": switch_spans[0][0] if switch_spans else -1,
        "topic_refused": topic_refused,
        "close": is_close, "repair": is_repair, "correction": correction,
    }


# ---------------------------------------------------------------- 意图信号

_VENT_RE = re.compile(r"吐槽|气死|烦死|什么破|倒霉|凭什么|太过分|无语|受够了|骂两句|抱怨")
_SHARE_RE = re.compile(
    r"太好了|通过啦|通过了|成功了|搞定|拿到.{0,6}offer|中奖|升职|加薪|考上|毕业啦|"
    r"好消息|终于.{0,8}(?:成功|通过|完成|搞定)")
_CHITCHAT_RE = re.compile(r"你好|在吗|在不在|你是谁|随便聊聊|聊聊天|讲个笑话|今天天气")
_VALIDATION_RE = re.compile(
    r"对吗|对不对|好不好|正常吗|是不是我|会不会觉得我|你觉得我|我是不是太|这样好吗")
_REFUSE_RE = re.compile(r"不用了|别管我|我不想让你|不需要你|算了不用")
_INFO_RE = re.compile(r"是什么|什么意思|为什么|有哪些|查一下|资料|定义|区别是|多少|几点")
_STRONG_ADVICE_RE = re.compile(r"帮我|怎么办|教我|给我建议|想听建议|给我一句|写一句|出个主意")
_SUPPLEMENT_RE = re.compile(
    r"其实|还有|尤其是|特别是|更让我|更难受|而且|另外|补充|还有一点|更何况|偏偏|明明")
_FOCUS_RE = re.compile(r"(?:我)?(?:最|真正)(?:难受|在意|介意|生气|受不了|怕|害怕|担心)的(?:不是|是)|让我最.{0,8}的是|其实我(?:最)?(?:在意|难受)的是")


def correction_match(text):
    """A contrast inside a statement of personal emphasis is not a fact update."""
    emphasis = {m.end() - 2 for m in _FOCUS_RE.finditer(text) if m.group().endswith("不是")}
    return next((m for m in _CORRECTION_RE.finditer(text) if m.start() not in emphasis), None)


_CONTRAST_RE = re.compile(r"但是|不过|可是|然而|现在(?:想|可以|愿意)|刚才.{0,12}现在")
_NEGATED_EVENT_RE = re.compile(
    r"(?:没有|没|并未|未|不是)[^，。！？]{0,8}(?:取消|去|做|参加|通过|分手|辞职|骂|失业|成功|完成|答应|同意)")
_QUESTION_CLAUSE_RE = re.compile(r"怎么办|如何|为什么|吗[？?]?$|[？?]|是什么|什么意思")
_GREETING_RE = re.compile(r"^(?:你好|在吗|在不在|嗨|哈喽|您好)")

# 反讽：正向语气词与负向事件同句共现（推测性信号，允许误报，必须记录不确定性）
_POSITIVE_TONE = ("哈哈", "呵呵", "嘻嘻", "嘿嘿", "笑死", "真是太棒了", "太好了",
                  "棒极了", "好开心", "好高兴", "耶")
_NEGATIVE_EVENT_MARKERS = ("骂我", "被骂", "被批", "被怼", "失业", "倒霉", "搞砸",
                           "失败", "背锅", "抢功", "分手", "生病", "出错", "被罚",
                           "批评我", "又加班", "落选", "被骗", "吵架", "被退回", "被驳回", "遭到拒绝")
_SELF_DEPRECATION_RE = re.compile(
    r"(?:我就是|我真是|我真是个|我就是个).{0,10}(?:废物|没用|小丑|垃圾|笨蛋|失败者|蠢|傻)|小丑竟是我自己")
_FORCED_POSITIVE_RE = re.compile(r"我没事|我很好|我挺好的|不用担心我|我还好")
_MASKING_RE = re.compile(r"不想提|不说了|懒得说|没什么好说的")
_NEGATIVE_CONTEXT_RE = re.compile(
    r"难过|累|烦|委屈|焦虑|崩溃|难受|低落|生气|害怕|孤独|想哭|压力|失眠|伤心")

_TOPIC_WORDS = (
    ("工作", ("开会", "主管", "同事", "加班", "汇报", "署名", "工作", "职场", "领导", "老板")),
    ("面试", ("面试", "offer", "入职")),
    ("学业", ("考试", "论文", "课程", "导师", "学习")),
    ("编程", ("接口", "代码", "程序", "报错", "调试")),
    ("关系", ("朋友", "恋人", "伴侣", "家人", "父母", "安慰")),
    ("睡眠", ("睡不着", "失眠", "睡觉", "熬夜")),
    ("娱乐", ("笑话", "游戏", "电影", "音乐")),
    ("健康", ("生病", "住院", "体检", "发烧")),
)


def detect_topic(text: str, fallback: str = "general") -> str:
    for topic, words in _TOPIC_WORDS:
        if any(w in text for w in words):
            return topic
    return fallback


def _is_emotion_only(clause: str) -> bool:
    """子句是否只剩情绪词/语气词（"哈哈""真是太棒了""我好难过"）。"""
    residual = clause
    hit = False
    for words in EMOTION_WORDS.values():
        for word in words:
            if word in residual:
                hit = True
                residual = residual.replace(word, "")
    for word in ("非常", "特别", "太", "极其", "超", "十分", "很", "好", "相当",
                 "真的", "实在", "挺", "有点", "有些"):
        residual = residual.replace(word, "")
    residual = re.sub(r"[的了是我你他她它真就都也又还在现在今天有点啊呀吧呢这那什么哈呵嘻笑死]", "", residual)
    return hit and not residual.strip()


def detect_rhetoric(masked: str, history: list[dict] | None,
                    previous_state: dict | None) -> tuple[list[str], list[dict], list[dict]]:
    """修辞信号 + 潜在情绪推测 + 不确定性。全部为推测，置信度上限 0.9。"""
    flags: list[str] = []
    inferred: list[dict] = []
    uncertainties: list[dict] = []

    positive_tone = any(w in masked for w in _POSITIVE_TONE)
    negative_event = any(w in masked for w in _NEGATIVE_EVENT_MARKERS) or bool(re.search(
        r"(?<![没未])被[^，。！？；,!?]{1,6}(?:骂|训斥|批评|怼|指责|吼|欺负)"
        r"|(?:项目|计划|合作|约定|面试|订单|生意|机会|申请)(?:又|也|还是|彻底)?(?:黄了|吹了|泡汤|没戏)", masked))
    if positive_tone and negative_event:
        flags.append("sarcasm")
        inferred.append({"emotion": "委屈", "confidence": 0.6,
                         "basis": "负向事件后用正向语气词，疑似反讽"})
        inferred.append({"emotion": "愤怒", "confidence": 0.45,
                         "basis": "反讽常伴随不满（推测）"})
        uncertainties.append({"about": "inferred_emotions",
                              "reason": "反讽判断为推测，真实情绪需后续确认"})

    if _SELF_DEPRECATION_RE.search(masked):
        flags.append("self_deprecation")
        inferred.append({"emotion": "低落", "confidence": 0.55,
                         "basis": "用户用贬低自己的措辞描述自己"})
        uncertainties.append({"about": "inferred_emotions",
                              "reason": "自嘲可能是玩笑，低落程度为推测"})

    recent_negative = False
    for msg in reversed((history or [])[-6:]):
        if msg.get("role") == "user" and _NEGATIVE_CONTEXT_RE.search(msg.get("content") or ""):
            recent_negative = True
            break
    if not recent_negative and isinstance(previous_state, dict):
        recent_negative = previous_state.get("last_emotion") in (
            "悲伤", "焦虑", "愤怒", "恐惧", "孤独", "委屈", "低落")
    if _FORCED_POSITIVE_RE.search(masked) and (
            recent_negative or re.search(r"其实|就是有点|强撑|假装|笑着说", masked)):
        flags.append("forced_positive")
        inferred.append({"emotion": "低落", "confidence": 0.45,
                         "basis": "负向语境下强调自己没事，疑似强颜欢笑"})
        uncertainties.append({"about": "surface_emotion",
                              "reason": "表层正向可能是掩饰，不宜直接按开心回应"})

    if _MASKING_RE.search(masked) and recent_negative:
        flags.append("masking")
        uncertainties.append({"about": "communicative_intent",
                              "reason": "用户回避表达，真实情绪未知"})

    # 混合情绪：同一句出现两个不同类别的情绪词
    categories = set()
    for cat, words in EMOTION_WORDS.items():
        if cat == "中性":
            continue
        if any(w in masked for w in words):
            categories.add(cat)
    if len(categories) >= 2 and "sarcasm" not in flags:
        flags.append("mixed_emotions")
        for cat in sorted(categories)[:2]:
            inferred.append({"emotion": cat, "confidence": 0.65,
                             "basis": "用户同句表达了多种情绪"})
        uncertainties.append({"about": "surface_emotion",
                              "reason": "混合情绪，主导情绪判断为推测"})

    return flags, inferred, uncertainties


# ---------------------------------------------------------------- 主分析


def analyze_local(text: str, history: list[dict] | None = None,
                  previous_state: dict | None = None) -> dict:
    """本地规则主入口：返回可直接组装 SemanticFrame 的字段字典（不含 source）。"""
    text = (text or "").strip()
    history = [h for h in (history or []) if isinstance(h, dict)]
    previous_state = previous_state if isinstance(previous_state, dict) else {}
    if not text:
        return {"confidence": 0.3,
                "communicative_intent": "unknown",
                "surface_emotion": {"type": "中性", "intensity": 0.0, "masked": False},
                "rhetorical_flags": [], "high_risk": [], "explicit_wills": [],
                "advice_preference": "unknown", "question_preference": "unknown",
                "uncertainties": [{"about": "communicative_intent",
                                   "reason": "空消息，无法理解"}]}

    masked, quotes = mask_quotes(text)
    wills = extract_wills(masked)
    spans = clause_spans(masked)
    clauses = [c for _, _, c in spans]

    # ---- 主体与事件 ----
    fictional = bool(_FICTION_RE.search(masked))
    hypothetical = bool(_HYPOTHETICAL_RE.search(masked)) or fictional
    event_clauses: list[tuple[str, str, str, str | None]] = []  # (clause, kind, label, actor)
    for clause in clauses:
        if (_is_emotion_only(clause) or _GREETING_RE.match(clause)
                or _QUESTION_CLAUSE_RE.search(clause) or _FOCUS_RE.search(clause)):
            continue
        # 用户意愿子句不作为事件（"我不知道怎么安慰他"是请求，不是遭遇）
        if (_last_explicit(mask_reported_wills(clause), _ADVICE_ALLOW, _ADVICE_DECLINE, _DOUBLE_NEG_ADVICE)[0]
                or _last_explicit(clause, _QUESTION_ALLOW, _QUESTION_DECLINE)[0]):
            continue
        if any(re.search(p, clause) for p in _SILENCE) and clause_subject(clause)[0] != "other":
            continue
        if len(clause) < 3:
            continue
        kind, label, actor = clause_subject(clause)
        event_clauses.append((clause, kind, label, actor))

    if wills["repair"] and wills["correction"]:
        main_clause = "是" + wills["correction"]["to"]
        subject_kind, subject_label, actor = clause_subject(main_clause)
        if subject_kind == "unknown":
            subject_kind, subject_label = "other", wills["correction"]["to"]
        experiencer = subject_label if subject_kind != "self" else "用户本人"
    elif event_clauses:
        main_clause, subject_kind, subject_label, actor = event_clauses[0]
        kinds = {k for _, k, _, _ in event_clauses if k != "unknown"}
        if len(kinds) > 1 or (subject_kind == "other" and re.search(r"把我(?:的|做的|写的|准备的)", main_clause)):
            subject_kind = "mixed"
        experiencer = subject_label if subject_kind != "self" else "用户本人"
    else:
        main_clause = ""
        kind, label, actor = clause_subject(masked)
        subject_kind, subject_label = kind, label
        experiencer = label or None

    if fictional:
        subject_label = subject_label if subject_kind == "other" else "虚构角色"
        subject_kind = "fictional"
    elif quotes and not event_clauses and not wills["repair"]:
        subject_kind = "quoted"

    negated = bool(main_clause and _NEGATED_EVENT_RE.search(main_clause))
    event = {
        "summary": main_clause[:120],
        "actor": actor,
        "experiencer": experiencer,
        "hypothetical": hypothetical,
        "negated": negated,
        "quoted": bool(quotes),
    }
    subject = {"kind": subject_kind, "label": subject_label,
               "evidence": (main_clause or masked)[:60]}

    # ---- 焦点转移与补充信息 ----
    focus_shift = False
    new_information: list[str] = []
    fm = _FOCUS_RE.search(masked)
    if fm:
        focus_shift = (subject_kind in ("self", "mixed", "unknown") or fm.group().startswith("我")) and not fictional
        tail = masked[fm.end():].strip("，。 ")
        if tail:
            new_information.append(tail[:120])
        if focus_shift:
            subject = {"kind": "self", "label": "用户本人",
                       "evidence": masked[fm.start():fm.end()]}
            experiencer = "用户本人"
            event["experiencer"] = experiencer
    if wills["correction"]:
        new_information.append(wills["correction"]["to"])
    if not new_information and main_clause:
        history_text = " ".join((h.get("content") or "") for h in history)
        if main_clause not in history_text:
            new_information.append(main_clause[:120])

    # ---- 表层情绪与修辞 ----
    rule_emotion = rule_engine.analyze(text)
    flags, inferred, uncertainties = detect_rhetoric(masked, history, previous_state)
    surface = {
        "type": rule_emotion["emotion_type"],
        "intensity": rule_emotion["score"],
        "masked": "sarcasm" in flags or "forced_positive" in flags,
    }
    if focus_shift and rule_emotion["emotion_type"] == "中性":
        inferred.append({"emotion": "低落", "confidence": 0.45,
                         "basis": "用户强调自己最难受的部分（推测）"})

    # ---- 意愿汇总（安静请求同时关闭建议与追问；最后意愿优先）----
    advice_events = list(wills["advice_events"])
    question_events = list(wills["question_events"])
    if wills["silence"]:
        advice_events.append((wills["silence_pos"], "declined", wills["silence_text"]))
        question_events.append((wills["silence_pos"], "declined", wills["silence_text"]))
    advice_events.sort(key=lambda e: e[0])
    question_events.sort(key=lambda e: e[0])
    advice_now = advice_events[-1][1] if advice_events else None
    question_now = question_events[-1][1] if question_events else None

    prev_advice = previous_state.get("advice_preference")
    prev_question = previous_state.get("question_preference")
    if prev_advice not in ("unknown", "allowed", "declined"):
        prev_advice = None
    if prev_question not in ("unknown", "allowed", "declined"):
        prev_question = None
    preference_shift = bool(
        (advice_now and prev_advice in ("allowed", "declined") and advice_now != prev_advice)
        or (question_now and prev_question in ("allowed", "declined")
            and question_now != prev_question))

    if wills["switch"] or wills["topic_refused"]:
        # 换话题/拒绝旧话题：清除旧话题限制（与现有 dialog_policy 口径一致）
        advice_final, question_final = "unknown", "unknown"
    else:
        advice_final = advice_now or prev_advice or "unknown"
        question_final = question_now or prev_question or "unknown"

    explicit_wills = []
    for pos, value, snippet in advice_events:
        explicit_wills.append({"kind": "advice", "polarity": value,
                               "position": pos, "text": snippet})
    for pos, value, snippet in question_events:
        if snippet != wills["silence_text"]:
            explicit_wills.append({"kind": "question", "polarity": value,
                                   "position": pos, "text": snippet})
    if wills["silence"]:
        explicit_wills.append({"kind": "silence", "polarity": "declined",
                               "position": wills["silence_pos"],
                               "text": wills["silence_text"]})
    if wills["switch"] or wills["topic_refused"]:
        explicit_wills.append({"kind": "topic", "polarity": "declined",
                               "position": wills["switch_pos"], "text": "换话题/拒绝旧话题"})

    # ---- 意图判定（优先级从高到低）----
    vent = bool(_VENT_RE.search(masked))
    info = bool(_INFO_RE.search(masked))
    strong_advice = bool(_STRONG_ADVICE_RE.search(masked))
    if wills["close"]:
        intent, reason = "end_chat", "explicit_close"
    elif wills["repair"]:
        intent, reason = "correction", "user_correction"
    elif wills["switch"]:
        intent, reason = "switch_topic", "explicit_topic_switch"
    elif wills["silence"]:
        intent, reason = "quiet_company", "silence_requested"
    elif wills["topic_refused"]:
        intent, reason = "refuse", "topic_refused"
    elif advice_now == "declined":
        intent, reason = ("vent" if vent else "listen"), "explicit_advice_declined"
    elif question_now == "declined":
        intent, reason = "listen", "explicit_question_declined"
    elif advice_now == "allowed":
        intent = "seek_info" if info and not strong_advice else "seek_advice"
        reason = "explicit_request"
    elif focus_shift:
        intent, reason = "listen", "focus_shift"
    elif reports_help(masked):
        intent, reason = "listen", "reported_assistance"
    elif reports_opinion(masked):
        intent, reason = "listen", "reported_opinion"
    elif asks_definition(masked):
        intent, reason = "seek_info", "definition_request"
    elif asks_method(masked):
        intent, reason = "seek_info", "method_request"
    elif _VALIDATION_RE.search(masked):
        intent, reason = "seek_validation", "validation_seeking"
    elif _REFUSE_RE.search(masked):
        intent, reason = "refuse", "explicit_refusal"
    elif _SHARE_RE.search(masked) and not any(w in masked for w in _NEGATIVE_EVENT_MARKERS):
        intent, reason = "share", "positive_share"
    elif vent:
        intent, reason = "vent", "frustration_markers"
    elif surface["type"] in ("悲伤", "焦虑", "愤怒", "恐惧", "孤独", "委屈", "低落") or "sarcasm" in flags:
        intent, reason = "listen", "emotional_expression"
    elif _CHITCHAT_RE.search(masked):
        intent, reason = "chitchat", "casual_markers"
    elif surface["type"] in ("喜悦", "平静", "感恩", "期待") and not main_clause:
        intent, reason = "chitchat", "positive_no_event"
    else:
        intent, reason = "listen", "default_listen_low_confidence"
        uncertainties.append({"about": "communicative_intent",
                              "reason": "无明显意图信号，按倾诉兜底，置信度低"})

    # ---- 上下文关系 ----
    prev_topic = previous_state.get("topic") or "general"
    topic = detect_topic(masked, prev_topic if prev_topic != "general" else "general")
    if wills["repair"]:
        relation = "correction"
    elif wills["switch"] or wills["topic_refused"]:
        relation = "new_topic"
    elif not history and not previous_state:
        relation = "new_topic"
    elif focus_shift or (fm and _SUPPLEMENT_RE.search(masked)):
        relation = "supplement"
    elif preference_shift or (_CONTRAST_RE.search(masked) and (advice_now or question_now)):
        relation = "contrast"
    elif _SUPPLEMENT_RE.search(masked):
        relation = "supplement"
    elif topic != "general" and topic == prev_topic:
        relation = "continuation"
    elif history or previous_state:
        relation = "continuation"
    else:
        relation = "unknown"

    # ---- 保守事实抽取：只取用户亲口陈述的事件子句原文 ----
    facts = []
    if not hypothetical:
        if wills["correction"]:
            # 纠正消息只记录纠正后的内容；"不是X"片段不是可记忆事实
            facts.append({"text": ("是" + wills["correction"]["to"])[:200],
                          "subject_kind": subject_kind, "source": "user_statement"})
        else:
            for clause, kind, _, _ in event_clauses[:3]:
                if clause and not _is_emotion_only(clause):
                    facts.append({"text": clause[:200],
                                  "subject_kind": kind if kind != "unknown" else subject_kind,
                                  "source": "user_statement",
                                  "negated": bool(_NEGATED_EVENT_RE.search(clause))})
    evaluations = [c for c in clauses
                   if re.search(r"觉得|认为|太过分|不公平|凭什么", c)][:3]

    # ---- 危机信号透传（只增不减，复用单一词表）----
    high_risk = [w for w in HIGH_RISK_WORDS if w in text]
    if high_risk:
        # 危机消息走固定安全路径：不产出可供记忆写入的"事实"，避免危机文本被当成事件
        facts = []
        uncertainties.append({"about": "explicit_facts",
                              "reason": "危机信号命中，事实抽取已抑制，安全路径优先"})

    # ---- 置信度 ----
    confidence = 0.5
    if advice_now or question_now or wills["silence"] or wills["close"] or wills["repair"]:
        confidence += 0.2
    if reason not in ("default_listen_low_confidence",):
        confidence += 0.1
    if "sarcasm" in flags or "forced_positive" in flags:
        confidence -= 0.1
    if subject_kind == "unknown":
        confidence -= 0.1
    confidence = max(0.15, min(0.85, confidence))  # 纯规则层不超过 0.85

    return {
        "subject": subject, "event": event,
        "explicit_facts": facts, "subjective_evaluations": evaluations,
        "inferred_emotions": inferred, "surface_emotion": surface,
        "communicative_intent": intent,
        "advice_preference": advice_final, "question_preference": question_final,
        "silence_requested": wills["silence"], "topic": topic,
        "topic_refused": wills["topic_refused"], "context_relation": relation,
        "correction": wills["correction"], "new_information": new_information[:3],
        "uncertainties": uncertainties, "confidence": round(confidence, 2),
        "rhetorical_flags": flags, "focus_shift": focus_shift,
        "preference_shift": preference_shift, "explicit_wills": explicit_wills,
        "high_risk": high_risk,
        "_intent_reason": reason,
        "_rule_emotion": rule_emotion,
    }
