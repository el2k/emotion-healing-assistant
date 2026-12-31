"""Match current user requests against public article metadata and headings.

A topic is a term from the library, never a snippet of private user text.
Aliases describe ways of asking, not article IDs or a list of expected replies.
"""
import re

from .semantic_understanding.rules import asks_definition, mask_quotes

# Specific methods take precedence over a general situation mentioned alongside.
_METHODS = {
    "情绪粒度": r"情绪粒度|情绪颗粒度|情绪的?精细度|命名情绪|给情绪.{0,3}命名",
    "情绪日记": r"情绪日记|三栏(?:表|法|记录)|记录(?:自己的)?情绪",
    "情绪ABC": r"(?:情绪|认知)的?abc(?:模型|理论)?",
    "呼吸": r"4[- ]?7[- ]?8|(?:深|慢|腹式)呼吸|呼吸(?:法|训练|练习|技巧|调节)|练(?:习)?呼吸",
    "着陆": r"着陆(?:法|技术|练习)?|扎根练习|五感(?:法|练习)|5[- ]?4[- ]?3[- ]?2[- ]?1",
    "肌肉放松": r"肌肉放松|放松肌肉|身体扫描",
    "正念": r"正念|冥想",
    "担忧时段": r"担忧(?:时段|时间|管理)|担心时间|推迟担忧",
    "行为激活": r"行为激活|小步行动",
    "清空清单": r"清空清单|睡前清单|清单法",
    "睡眠卫生": r"睡眠卫生",
    "专业帮助": r"专业帮助|心理咨询|要不要就医|需不需要看医生|求助信号",
    "陪伴": r"(?:安慰|支持|陪伴|帮助).{0,8}抑郁|抑郁.{0,12}(?:陪伴|安慰|支持)",
    "运动": r"运动(?:与|和|对|能|可以|会).{0,8}(?:情绪|心情|抑郁)|运动改善",
}
_SCENES = {
    "睡眠卫生": r"睡不着|睡不好|失眠|入睡困难|睡眠质量|调整作息|难以入睡|睡得不好",
    "惊恐发作": r"惊恐发作",
    "焦虑机制": r"焦虑(?:情绪)?(?:是|有|会|的机制|怎么)|(?:缓解|减轻|应对|理解|处理|解释|面对|为什么会|什么是|讲讲)焦虑",
    "抑郁科普": r"抑郁(?:症)?(?:是|和|的症状)|(?:什么是|理解|解释)抑郁",
}
_BEDTIME = re.compile(r"睡前|睡觉前|入睡|上床|躺下|躺在床|晚上|临睡|睡不着")
_RACING = re.compile(
    r"想.{0,6}(?:明天|事情|工作|不停)|反复想|复盘|胡思乱想|想东想西|想太多|思绪"
    r"|脑.{0,8}(?:停不下|关不掉|转|想|都是|全是)|惦记.{0,6}(?:明天|工作|安排)")
_DECLINE = re.compile(r"(?:不想|不愿|不需要|不喜欢|不要|不用|不做|别(?!人)|拒绝|不适合|不考虑|不谈|不提|不练|排除|除了)[^，。！？,!?；;\n]{0,10}$")
_GENERIC = {"放松", "练习", "沟通", "焦虑", "情绪", "陪伴", "抑郁", "睡眠", "清单", "急性焦虑", "情绪调节", "生活方式", "专业帮助"}


def mentions(text, pattern):
    for m in re.finditer(pattern, text, re.I):
        if not _DECLINE.search(text[:m.start()]) and not re.match(
                r"(?:就)?(?:算了|不要|不需要|不想|没用|不适合|先不)", text[m.end():]):
            return True
    return False


def declines_resource(message):
    """Do not re-offer a declined technique through a separate action card."""
    text = mask_quotes(message)[0]
    cues = (*_METHODS.values(), r"呼吸|练习|建议|资源|推荐|方法")
    return any(re.search(pattern, text, re.I) and not mentions(text, pattern)
               for pattern in cues)


def _terms(text, articles):
    methods = {term: 5 for term, pattern in _METHODS.items() if mentions(text, pattern)}
    if methods:
        return methods

    # Admin-added articles are searchable immediately without another dictionary entry.
    terms = {}
    for a in articles:
        if a.category == "危机求助":
            continue
        for tag in re.split(r"[,，、]", a.tags or "") + [re.split(r"[：:？?]", a.title)[0]]:
            tag = tag.strip()
            if (3 <= len(tag) <= 24 and tag not in _GENERIC and tag not in _METHODS
                    and mentions(text, re.escape(tag))):
                terms[tag] = 4
    if (_BEDTIME.search(text) and _RACING.search(text)
            and not re.search(r"(?:不想|不要|不用|别).{0,6}(?:清单|写下来)", text)):
        terms["清空清单"] = 3
    for term, pattern in _SCENES.items():
        if mentions(text, pattern):
            terms.setdefault(term, 2)
    return terms


def query(message, articles):
    masked, quotes = mask_quotes(message)
    # A short quoted *term* may be the object of a definition request.
    definition = asks_definition(masked) or bool(re.search(
        r"讲讲|介绍一下|解释一下|什么时候(?:需要|应该)", masked))
    if definition and len(quotes) == 1 and re.fullmatch(r"[\w -]{2,16}", quotes[0]):
        masked = masked.replace("，" * (len(quotes[0]) + 2), quotes[0], 1)
    # Narrow a mixed request to its explicit target if that clause has one.
    target = re.split(r"[，。！？,!?；;]\s*(?=(?:请|帮我|教我|想学|我想学|你能|能不能|如何|怎么))", masked)[-1]
    if target != masked:
        specific = _terms(target, articles)
        # A separate task supersedes an earlier symptom. A bare "怎么办"
        # instead depends on the preceding description.
        if specific or re.match(
                r"(?:请)?(?:你能|能不能)?(?:帮我|教我|如何|怎么)(?:想想)?(?:怎么|如何)?"
                r"(?:准备|请假|写|整理|规划|拒绝|修改|安排|回复|沟通|和好)", target):
            return specific, definition
    return _terms(masked, articles), definition


def rank(article, sections, term, priority, definition, emotion):
    """Require topical evidence before scoring the answer format or emotion."""
    title = article.title.replace(" ", "")
    tags = [t.replace(" ", "") for t in re.split(r"[,，、]", article.tags or "")]
    if article.category == "危机求助" and term != "专业帮助":
        return None
    metadata = (6 if term in title else 0) + (4 if term in tags else 0)
    best = None
    for index, (heading, body) in enumerate(sections):
        if not body or not (metadata or term in heading):
            continue
        score = metadata + 3 * (term in heading) + (term in body)
        if definition:
            score += 7 if re.search("什么是|原始任务|原理|澄清|为什么|信号|特征", heading) else 0
            score += 8 * (index == 0)
            if term in heading:
                score += 6
        elif re.search("步骤|方法|怎么做|做法|练习|入门|七条|记录法|清单|怎么开始|可以说|可以做", heading):
            score += 7
        elif re.search("原则|该做什么|核心", heading):
            score += 3
        # Do not use article insertion order to resolve equal scores.
        key = (priority, score, bool(emotion and emotion in (article.category or "")), -index)
        if best is None or key > best[0]:
            best = (key, index)
    return best
