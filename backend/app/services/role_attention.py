"""Choose an alternative focus using explicit first-person evidence only.

The caller handles policy, scene selection and limits. This module never
receives assistant history or writes relationship or permission state.
"""
import re

from .semantic_understanding.rules import clause_spans


# Accept a small, inspectable set of assertions. Do not match a noun such
# as 我朋友, an embedded speaker, or a signal across a clause boundary.
_LEAD = r"(?:可[是]?|但[是]?|不过|只是|其实|后来|今天|昨天|现在|刚才|当时|昨晚)?"
_OWN = re.compile(
    "^" + _LEAD +
    r"(?:[^我你他她说问：:\s]{1,10}(?:的时候|那会儿))?"
    r"我(?:自己|心里|其实|真的|还是|现在|刚刚|终于|忽然|突然|不由得|也|却|又|还|就|才|特别|有点|挺|很|最(?!后)|更){0,4}")
_CONTINUATION = re.compile(r"^(?:心里|其实|真的|还是|现在|也|却|又|还|就|才|特别|有点|挺|很|最|更){0,4}")
_CUES = {
    "effort": re.compile(r"(?:反复(?:练|改|试|做|核对)|熬了夜|(?:忙|等|练|改|跑|试|写|折腾|花|做|准备)了(?:快|足足|整整|将近)?[零一两二三四五六七八九十百半\d]+(?:遍|次|趟|天|晚|个月|小时|分钟))"),
    "choice": re.compile(r"(?:最后|主动|亲自)?(?:选了|挑了|决定了|决定要|留下了|保留了|放弃了|选定了)"),
    "preference": re.compile(r"(?:喜欢|偏爱|在意|舍不得|想要|看重|盼着|期待)(?!不)"),
    "relief": re.compile(r"(?:松了(?:一)?口气|放下心来|如释重负|轻松多了|放心了)"),
    "joy": re.compile(r"(?:开心|高兴|得意|美滋滋|美得|好开心|太开心|乐坏了)(?!果|不起来|了吗)"),
    "concern": re.compile(r"(?:担心|害怕|怕|犹豫|没底|纠结)(?!是|不怕)"),
    "distress": re.compile(r"(?:难过|难受|委屈|失落|不是滋味|不舒服|心里发堵|好累|累了)"),
    "longing": re.compile(r"(?:想念|怀念|惦念|想[他她](?:了|[。！]|$)|想家了)"),
    "memory": re.compile(r"(?:想起|忆起|回想起|回忆起)了?(?:以前|从前|那年|当年|那次|小时候|童年|过去|上学|当时|去年|那天)"),
    "witness": re.compile(r"(?:在(?:旁边|一旁|边上|现场)(?:看着|听着)|亲眼看到|亲眼看见|亲耳听见|(?:看着|听着)(?:心里|都|就|有点|挺|很))"),
}
_UNSAFE_CONTEXT = re.compile(
    r"[?？]|要是|如果|假如|假设|倘若|比如|听说|转述|告诉我|跟我说|"
    r"(?:他|她|朋友|同事|对方|同学|家人|爸|妈)(?:还|又|曾经)?(?:说|问|写道)|"
    r"不是说我|并非我|并不是我|我没有说|我没说|(?:我|你)是说|"
    r"才怪|开玩笑|是装的")
# An unquoted report may span multiple clauses. Require an embedded "我"
# rather than blacklisting nouns such as the reply in “我收到了回复，挺开心的”.
_REPORTED_SELF = re.compile(
    r"(?:(?<!老实)(?<!坦白)(?<!这么)(?<!小)说|问|写道|表示|回复道|回答|以为|不觉得|不认为)(?:道|过|了)?"
    r"\s*[，,：:\n]\s*" + _LEAD + "我")
_EXCLUDED_PREFERENCE = re.compile(r"(?:喜欢|偏爱|在意|想要|看重|期待)的(?:并|倒|可)?不是")
_IMPLICIT_FEELINGS = {"joy", "relief", "distress", "concern", "longing"}
_ATTRIBUTIVE = re.compile(r"的(?![呀啊呢嘛哦啦吧]*$)")


def reports_first_person(text):
    """The apparent first person may be the quoted speaker."""
    return bool(_REPORTED_SELF.search(text))


def conditional_effort(text):
    """A count before 的话 can describe a condition, not an accomplished action."""
    for _, _, clause in clause_spans(text):
        clause = clause.strip()
        speaker = _OWN.match(clause)
        if speaker:
            effort = _CUES["effort"].match(clause, speaker.end())
            if effort and clause.startswith("的话", effort.end()):
                return True
    return False


def choose(profile, text, scene):
    """Return one static instruction. An empty result preserves the prior plan."""
    if reports_first_person(text) or conditional_effort(text) or _UNSAFE_CONTEXT.search(text):
        return None
    evidence = set()
    previous_self = False
    last_end = 0
    for start, end, clause in clause_spans(text):
        clause = clause.strip()
        speaker = _OWN.match(clause)
        # Carry only a single unbroken first-person statement across a comma.
        # A named third party, reported speech or new sentence breaks the link.
        inherited = previous_self and text[last_end:start] in ("，", ",")
        last_end = end
        previous_self = bool(speaker and re.match(
            r"选了|改了|试了|忙了|等了|完成了|拿到|做完|做了|跑了|写了|练了|收到|看完|听完|回到|走到",
            clause[speaker.end():]) and not re.search(r"他|她|让|说|问|觉得|假装", clause))
        if not speaker and not inherited:
            continue
        if re.search(r"吗$|么$|并没有|并不是", clause):
            continue
        statement = clause[(speaker or _CONTINUATION.match(clause)).end():]
        for key, pattern in _CUES.items():
            match = pattern.match(statement)
            if not match or statement.startswith(("个鬼", "个屁", "个毛线"), match.end()):
                continue
            if key == "preference" and _EXCLUDED_PREFERENCE.match(statement):
                continue
            # “很开心的是她” introduces its own subject. Keep the user's
            # preceding action, but don't inherit this feeling across the comma.
            if not speaker and (key not in _IMPLICIT_FEELINGS
                                or _ATTRIBUTIVE.match(statement, match.end())):
                continue
            evidence.add(key)
    # An explicit difficulty must not turn into praise for effort. Likewise,
    # avoid projecting distress onto a celebration.
    if scene == "good_news":
        evidence &= {"choice", "effort", "relief", "joy"}
    elif "longing" in evidence:
        evidence = {"longing"}
    elif scene == "setback" or evidence & {"distress", "concern"}:
        evidence -= {"joy", "relief"}
    options = profile.get("attention")
    if not evidence or not isinstance(options, list):
        return None
    for option in options:
        if not isinstance(option, dict):
            continue
        key, instruction = option.get("cue"), option.get("instruction")
        if (isinstance(key, str) and key in evidence and isinstance(instruction, str)
                and 0 < len(instruction.strip()) <= 80):
            return {"cue": key, "candidates": sorted(evidence), "focus": instruction}
    return None
