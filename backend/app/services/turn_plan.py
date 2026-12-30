"""Shared selection and rendering of one turn for all enabled focus profiles.

Factual subject, permission, and style are independent. The renderer never
grants an action, changes memory, or inserts past model output as instructions.
"""
import re

from ..config import settings
from . import response_focus
from .semantic_understanding.rules import clause_spans, clause_subject, mask_quotes

# Only explicit experience or an unambiguous implied first person. A model's
# "other" may describe the person being observed, not the speaker observing.
_PERCEPTION = re.compile(r"路过|途经|经过|闻到|看到|看见|听到|听见|碰见|瞧见|遇见|撞见|发现")
_IMPLIED_SELF = re.compile(
    r"^(?:今天|昨天|早上|晚上|刚才|刚刚|刚|下班|上班|放学|回家|出门|散步|在路上|路上|回家路上|时|的时候|又|还){0,5}"
    r"(?:在[\u4e00-\u9fff]{0,8}(?:门口|路口|街口|楼下|路边|街边|桥上|站台|附近|公园|广场))?$")
_DESIRE = re.compile(r"我(?:本来|其实|原本|很|有点|还|还是|也|挺|真|正)?(?:想|打算|准备|希望|心动|愿意|考虑)")
_DOUBT = re.compile(r"(?:又|却|但|不过|可是|只是|就是|还|有点|同时)(?:我|又|有点|也|挺|还是){0,3}(?:担心|怕|犹豫|顾虑|纠结)")
_DIRECT = re.compile(
    r"[?？]|你(?:觉着|觉得|说呢|看呢|认为|建议|怎么看|能不能)|该不该|该怎么|合适吗|好不好|给个主意"
    r"|能否|请问|能不能|给点意见|给我出|麻烦你|吗[。！!\s]*$|(?:^|[，。！？,!\s]|你|可以|请|能)帮我")
_REPORTED = re.compile(r"听说|据说|转述|告诉我|跟我说|问我|他说|她说")
_NOT_SEEN = re.compile(r"如果|假如|说|告诉|希望|想象|梦里|没|别|你|从未|想要?|打算|明天|准备|以后|差点")
_UNCERTAIN = re.compile(r"(?:不太确定|不确定|没把握|担心|不清楚)(?:自己|我)?能不能(?!帮我|给我)")
_RECIPIENT = re.compile(
    r"(?:帮我|替我|给我|请你|麻烦你|(?:^|[，,。！？!?；;\n])\s*(?:请|能否|能不能)?)"
    r"(?:写|拟|起草|草拟|代写)(?!了|过)(?:一?[条段封份个])?"
    r"(?:[^，。！？\n]{0,26}(?:短信|消息|邮件|通知|邀请函|申请信|询问信|私信|给[^，。！？\n]{1,10}的话)"
    # A unit followed directly by an outbound verb can omit the message noun.
    r"|(?:一?句(?:话)?|一?段(?:话)?|一?条)?[，, ]?(?:发|转|寄)给"
    r"(?!我(?:自己)?(?:看|听|[，,。！？\s]|$)|自己|你(?:看|听))[^，,。！？\s]{1,16}(?=[，,。！？\s]|$))")
_FEASIBILITY = re.compile(
    r"(?:^|[，。！？,!?；;\n])\s*你(?:说|觉得|看|认为)[，, ]?我[^，。！？,!?；;\n]{0,20}"
    r"(?:能|可以|适合|来得及|有机会)[^，。！？,!?；;\n]{0,12}(?:吗|么|[？?])\s*[？?。 ]*$")
_PARTIAL_AGREEMENT = re.compile(
    r"(?:^|[，。！？,!?；;\n])\s*(?:其实|说实话|老实说)?我(?:也|倒也|确实|的确|其实也)"
    r"(?:觉得|认同|同意|理解|承认)[^。！？?!\n]{1,80}[，,。；;]\s*(?:可是|可(?!以)|但是|但|不过|只是)")


def _direct_request(text):
    return _DIRECT.search(_UNCERTAIN.sub("", text))


# Require a request addressed to us. Describing someone else's request, a
# quoted command or withdrawing one must not start or extend a drafting task.
_DRAFT_START = re.compile(
    r"(?:^|[，,。！？!?；;\n])\s*(?:请|能不能|能否|可以|麻烦)?(?:你)?(?:帮我|替我|给我)"
    r"(?:(?:给|向|发给|回给)[^，,。！？!?；;：:\n]{1,12}?)?(?:写|拟|起草|起)(?!了|过|完)"
    r"一?[条段封份个]?(?:给[^，,。！？!?；;：:\n]{1,12}的)?(?:微信|邮件|短信|消息|通知|私信|信件|邀请函|申请信)")
_DRAFT_EDIT = re.compile(
    r"(?:^|[，,。！？!?；;：:\n])\s*(?:请|麻烦)?(?:你)?(?:再|帮我|替我|给我)?"
    r"(?:改一下|改一版|改成|改为|调整一下|润色一下|重写|重拟|补上|加上|删掉|去掉|"
    r"把[^，,。！？!?；;：:\n]{1,18}(?:改成|改为|删掉|去掉|换成)|"
    r"(?:在)?(?:消息|邮件|微信|短信|信|正文)?(?:的)?(?:末尾|最后|结尾|开头)(?:再|替我|帮我)?(?:问|加|补|写))")
_STOP_DRAFT = re.compile(
    r"(?:别|不用|不要|不需要|先不|不想)(?:你|再|先|你再)?(?:帮我|替我|给我)?(?:写|拟|改|润色|起草|代写)"
    r"(?:了|什么|[，,。！？!?；;\s]|$)|只想说说|只想聊聊|先听我说|换个?话题|算了不发")


def draft_request(clean, previous):
    if _STOP_DRAFT.search(clean) or re.search(r"再解释|多个版本|分析一下|怎么写|写作技巧", clean):
        return False
    return bool(_DRAFT_START.search(clean) or (previous and _DRAFT_EDIT.search(clean)))


def recipient_draft(clean):
    return bool(not _STOP_DRAFT.search(clean) and _RECIPIENT.search(clean) and not re.search(
        r"再解释|多个版本|分析一下|怎么写|写作技巧", clean))


def enabled(pid):
    return (settings.TURN_PLAN_ENABLED and settings.RESPONSE_FOCUS_ENABLED
            and settings.DIALOGUE_ENGINE_V3 and settings.ROLE_CARDS_ENABLED
            and pid in response_focus.active_roles())


def weighing(text, frame):
    """A stated wish followed by a reservation, without an explicit request."""
    if (frame.event.hypothetical or frame.focus_shift
            or any(flag.value != "mixed_emotions" for flag in frame.rhetorical_flags)
            or frame.subject.kind.value in ("quoted", "fictional") or _direct_request(text)):
        return False
    # An immediate adversative continuation can cross one sentence break.
    # Never inherit a reservation from a different speaker.
    active = False
    speaker_is_user = False
    last_end = 0
    for start, end, clause in clause_spans(text):
        if re.search(r"[。！？!?；;\n]", text[last_end:start]) and not _DOUBT.match(clause.strip()):
            active = False
        last_end = end
        wish = _DESIRE.search(clause)
        if wish:
            active = (clause_subject(clause[:wish.end()])[0] == "self"
                      and not re.search(r"问|劝|让|以为|听说|觉得|如果|假如|说", clause[:wish.start()]))
            speaker_is_user = active
        elif speaker_is_user and re.fullmatch(r"(?:还|真|也)?(?:有点|挺|很)?心动(?:了|的)?", clause.strip()):
            active = True
        elif _REPORTED.search(clause) or (
                not _DOUBT.search(clause) and clause_subject(clause)[0] == "other"):
            active = speaker_is_user = False
        if active:
            tail = clause[wish.end():] if wish else clause
            doubt = _DOUBT.search(tail)
            if doubt:
                prefix = tail[:doubt.start()].strip()
                if not wish:
                    return prefix in ("", "我", "心里", "可我", "只是我")
                return not re.search(r"(?:他|她|家里人|爸妈|朋友|同事|对方)$", prefix)
    return False


def observed(message, frame):
    if (frame.high_risk or frame.event.hypothetical or frame.event.quoted
            or frame.explicit_wills or frame.rhetorical_flags or frame.focus_shift
            or frame.topic_refused or frame.silence_requested
            or frame.surface_emotion.type not in ("中性", "平静", "喜悦")
            or frame.subject.kind.value in ("quoted", "fictional")
            or frame.communicative_intent.value not in ("listen", "share", "chitchat")
            or _direct_request(message)):
        return False
    text = mask_quotes(message)[0]
    subject = "unknown"
    for _, _, clause in clause_spans(text):
        if _REPORTED.search(clause):
            return False
        cue = _PERCEPTION.search(clause)
        if not cue:
            kind = clause_subject(clause)[0]
            if kind != "unknown":
                subject = kind
            continue
        prefix = clause[:cue.start()].strip()
        if _NOT_SEEN.search(prefix) or re.search(r"说|想|希望", clause[cue.end():]):
            return False
        kind = clause_subject(prefix)[0]
        return kind == "self" or (kind == "unknown" and subject != "other"
                                 and bool(_IMPLIED_SELF.fullmatch(prefix)))
    return False


def prepare(action, decision, frame, message):
    """Select the highest-priority purpose before the optional scene lens."""
    if not enabled(action["id"]) or action["move"] == "quiet":
        return
    reason = decision.get("reason")
    behavior = decision["behavior"]
    clean = mask_quotes(message)[0]
    if decision.get("recipient_draft"):
        action["recipient_draft"] = True
        action["ask_recipient"] = bool(
            re.search(r"问问|问下|问一下|问清|问一句|问(?:能|可|是|周|几)|询问|咨询|核实", clean)
            and not re.search(r"(?:别|不|无需|不用|不要)(?:再|去|向.{1,8})?(?:询问|问|咨询|核实)", clean))
    if action["one_sentence"] or action.get("recipient_draft"):
        mode = "draft"
    elif action["stage"] == "user_distance" or action["masked"] or frame.topic_refused:
        mode = "restrained"
    elif behavior in ("listen", "chat") and _FEASIBILITY.search(clean):
        action["feasibility"] = True
        mode = "task"
    elif (behavior in ("help", "repair", "close", "switch_topic")
          or reason in ("memory_context", "invited_question")
          or (behavior == "chat" and _direct_request(message))
          or (behavior == "listen" and re.search(r"^你.{0,30}[吗呢？?]", message))):
        mode = "task"
    elif reason == "weighing":
        mode = "weighing"
    elif behavior in ("chat", "listen") and action["move"] not in ("space", "chat") and observed(message, frame):
        mode = "observation"
    else:
        mode = "standard"
    action["delivery"] = mode


def select_approach(action, decision, frame, message):
    """Pick one role-specific response after permissions and factual limits."""
    mode = action.get("delivery")
    if (not mode or mode in ("restrained", "draft") or action["stage"] == "user_distance"
            or frame.high_risk or frame.topic_refused or action["masked"]
            or action["move"] in ("quiet", "chat", "space")):
        return None
    reason = decision.get("reason")
    if "self_correction" in action.get("fact_limits", ()):
        key = "self_correction"
    elif mode == "weighing":
        key = mode
    elif (decision["behavior"] == "help" and decision.get("allow_advice") and decision.get("kb")
          and reason != "definition_request"):
        key = "help"
    elif (decision["behavior"] == "listen" and mode == "standard"
          and not action.get("response_focus") and not frame.focus_shift):
        if (frame.subject.kind.value not in ("quoted", "fictional")
                and reason not in ("explicit_listen", "explicit_no_question")
                and not frame.event.hypothetical and _PARTIAL_AGREEMENT.search(mask_quotes(message)[0])):
            key = "partial_agreement"
        elif frame.subject.kind.value in ("quoted", "fictional", "other"):
            return None
        else:
            key = "listen"
    else:
        return None
    text = response_focus.approach(action["id"], key)
    if text:
        return {"kind": key, "instruction": text}


def render(decision, character_context, recent):
    from . import dialog_policy, role_card
    card = decision["card"]
    mode = card["delivery"]
    lines = [character_context]
    # The scene already determines what to say. A second generic move may
    # contradict it, especially a repair or a forced "change of perspective".
    if (mode in ("observation", "weighing", "voice", "self_correction", "restrained", "draft")
            or (mode == "task" and decision["behavior"] in ("chat", "listen"))
            or card.get("response_focus") or card.get("approach")):
        lines.append(role_card.cooldown(card, recent))
    else:
        lines.append(role_card.direction(card, recent))
    if recent:
        lines.append("别沿用上一条回复的句型。")
    lines.append("安全守则始终优先。本轮行为与用户原话约束角色口吻和示范。")
    lines.append(dialog_policy.behavior_prompt(decision))
    return "\n".join(line for line in lines if line)
