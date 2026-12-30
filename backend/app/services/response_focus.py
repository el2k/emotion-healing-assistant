"""Select one evidence-based conversational focus after permissions have been settled."""
import json
import logging
import re
from functools import lru_cache
from pathlib import Path

from ..config import settings
from . import role_attention
from .semantic_understanding.rules import clause_spans, correction_match, mask_quotes, user_corrects_self

_SCENES = {"everyday": "日常分享", "setback": "遇到困难", "self_minimization": "淡化投入", "wish": "表达心愿",
           "good_news": "明确进展", "correction": "更正", "pending_news": "尚未确定的好消息"}
# These are evidence gates, not diagnoses. A missing signal selects a neutral alternative.
_SIGNALS = {
    "self_judgment": r"我(?:真|果然|还是|就是|怎么)?(?:不行|没用|很差|不好|太笨|真笨)|都怪我|怪我自己|我自己的错",
    "detail": r"刚发现|居然|竟然|特意|有趣|好玩|没想到|好笑",
    "distress": r"难过|委屈|堵得慌|心里.{0,3}堵|好丧|特丧|难受|失落|可惜",
    "effort": r"反复|熬夜|费了|花了|折腾|好不容易|整整|攒了|忙了|(?:改|试|做|练|画|写|跑|等|准备|学|花)了?.{0,4}[一二两三四五六七八九十百半多\d]+(?:遍|次|趟|天|晚|个?月|小时|分钟|年)",
    "relief": r"松了口气|松了一口气|轻松多了|如释重负|终于放心",
    "choice": r"我(?:自己|还是|最后|特意|主动|居然|就)?(?:选|决定|留着|留下|没删|放弃|挑了|换了|挪了)",
    "contribution": r"署名|功劳|汇报时|分工|我负责|我做的|我写的|算在我|只提了",
    "expression": r"我(?:终于|还是|主动|鼓起勇气|第一次)?(?:开口|说出|说了|提出|表达|告诉|(?:喜欢|更想|想要)(?!的(?:并|倒|可)?不是))",
    "unsaid": r"没(?:有|敢|能)?(?:开口|说出口|出声|说话)|咽了回去|一句.{0,3}没说|话到嘴边",
    "contrast": r"说好|明明|答应|结果却|本来|承诺|约定|变卦|落差",
    "achievement": r"我.{0,12}(?:完成了|通过了|考过|拿到|做完|做到了|成功了|交了|没看稿)",
    "progress": r"通过了|过啦|成了|完成了|拿到|收到了|回信|回复了|得到|做到了|没看稿|入选|成功|签收|录取",
}
_DOWNPLAY = re.compile(r"随手|随便.{0,3}(?:画|写|做|弄)|没费(?:什么|多少)?(?:心|力|功夫)|顺手|小事一桩|没做什么")
_SIMILAR = re.compile(r"(?<![好图影视头想塑录摄偶肖])像(?!是?要|话|片|素|机|头)|[相类]似|仿佛")
_PENDING = re.compile(r"打算|计划(?:在|去|下|明|周|把|要)|准备(?:去|要|下|明|周|把|给|在|参加)|想(?:要)?(?:买|订|购|投|去|试|报名|参加|签|请|卖|刊|做|装)|有意向|拟于|待定|等.{0,5}通知|还没(?:确定|定|签|买|收到)|等真.{1,8}来")
_UNCERTAIN = re.compile(r"好像|也许|大概|猜测?|推测|估计|可能|大约|说不定|似乎|以为|应该(?:是|会|能|对|已|没|到)|不确定|没准")
_CORRECT = re.compile(r"更正|纠正|搞错了|弄错了|说错了|改到|没变[，,]还是")
_CONFIRMED = re.compile(r"确认(?:了|过|就是|是)|认出了|确定就是|已经(?:买|卖|交|付|装|签|种|刊|发|完成|成交)|已成交|签收了|正式获批|下单了")
_DENIED_RESULT = re.compile(
    r"(?:没(?:有)?|未|不曾)(?:能|能如愿)?(?:拿到|获得|得到|通过|完成|成功|考过|收到|等到|入选|签收|被?录取)")
_WEEKDAY = re.compile(r"(?:周|星期|礼拜)([一二三四五六日天])")
# Only fixed labels and instructions may enter system text or the decision trace.
LIMITS = {
    "similar": "相似或联想不代表认出了同一对象，不断言原型或对方看到了哪个细节。",
    "pending": "把意向和已发生的进展分开，未明说的成交、完成或获批都不补写。",
    "uncertain": "保留用户的猜测语气，别写成确认的结果或他人的真实想法。",
    "corrected": "采用最新更正，不沿用旧说法或助手先前的猜测。只在自己确实说错时道歉。",
    "self_correction": "用户正在更正自己提供的资料。直接接住新事实，保留没变的部分，不揽错、不道歉、不承诺以后记住。",
    "other": "主体是他人，不能把对方做的事情或取得的结果写成用户本人的经历。",
    "cause": "不要替用户补写原因。只接对方亲口说出的理由，先前助手的猜测不能作证。",
    "choice": "保留用户明确说过的不愿意。担心后果和不愿做某事可以同时成立，别用猜测推翻其选择。",
}

_CHOICE = re.compile(r"我(?:是|确实|真|真的|就|还是|也|已经|现在){0,3}(?:不想|不愿意|不愿)([\u4e00-\u9fff]{1,14})(?=[，。；！、,;!\s]|$)")
_CHOICE_RESET = re.compile(r"改主意|换个?话题|还是想|现在想|决定了|不是不想|并非不想|我愿意|我想通了|我(?:现在|又)?想去")
_PAIRED_CHOICE = re.compile(
    r"(?:^|[，,。！？；\n])\s*(?:但|不过|可是|其实)?我(?:还是|只|也|更|仍然|现在)?"
    r"(?:想|愿意|打算|决定)[^你他她问，,。！？；\n]{1,18}[，,]\s*"
    r"(?:但|却|也)?(?P<refusal>不想|不愿意|不愿)")


def _latest_choice(message, history):
    """Use only a short window of user turns. A change of mind ends the inference."""
    users = [m.get("content", "") for m in history or [] if m.get("role") == "user"]
    for raw in [message, *reversed(users[-2:])]:
        unquoted = mask_quotes(raw)[0]
        # In “我想参加，但不想主持” the second clause inherits the first
        # subject. Do not carry a subject across a quote or a sentence break.
        inherited = {m.start("refusal") for m in _PAIRED_CHOICE.finditer(unquoted)}
        for start, _, clause in reversed(clause_spans(unquoted)):
            if _CHOICE_RESET.search(clause):
                return ""
            implicit = re.match(r"\s*(?:但|却|也)?(不想|不愿)", clause)
            if implicit and start + implicit.start(1) in inherited:
                clause = "我" + clause[implicit.start(1):]
            choice = _CHOICE.search(clause)
            if choice and not re.search(r"告诉|问|说|以为|要是|如果|假如|万一|跟|向|让|劝|替",
                                        clause[:choice.start()]):
                return choice[1].removesuffix("了")
    return ""


def _reverses_choice(reply, choice):
    if not choice:
        return False
    for m in re.finditer(r"你(?:其实|并|本来)?(?:不是|并非)(?:不想|不愿意|不愿)([\u4e00-\u9fff]{1,14})[，,](?:只是|而是|是)", mask_quotes(reply)[0]):
        if m[1] == choice or m[1] + "去" == choice or m[1] + "来" == choice:
            return True
    return False


@lru_cache(maxsize=1)
def _profiles():
    """A broken optional rule table must not prevent startup or disable base cards."""
    try:
        profiles = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf8"))
        for profile in profiles.values():
            for key in _SCENES:
                rule = profile[key]
                if key in ("wish", "pending_news"):
                    fields = [rule]
                else:
                    fields = [rule["focus"], rule["stance"]]
                    if "requires" in rule:
                        if rule["requires"] not in _SIGNALS:
                            raise ValueError("unknown signal")
                        fields.append(rule["fallback"])
                if not all(isinstance(v, str) and 0 < len(v) <= 80 for v in fields):
                    raise ValueError("bad focus text")
        return profiles
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        logging.getLogger(__name__).warning("回应重点配置不可用，保留原角色卡和事实限制")
        return {}


_CUE_FOCUS = {
    "effort": "只回应本人实际投入的那一步。", "choice": "尊重本人明说的选择。",
    "preference": "只接本人说出的偏好。", "relief": "陪对方松一口气，不推断前因。",
    "joy": "停在确实让人高兴的细节。", "concern": "接住顾虑，不预判结果。",
    "distress": "听清哪里不好受，别忙着鼓劲。", "longing": "接住思念，不补写关系。",
    "memory": "停在明说的回忆里，不编共同经历。", "witness": "只谈亲眼见到的细节。",
}


def _expand(style):
    """Compile authored choices into the same evidence gates used by the original cards."""
    voice, listen, good, weighing, help_text = (
        style[key] for key in ("voice", "listen", "good_news", "weighing", "help"))
    if not all(isinstance(v, str) and 0 < len(v.strip()) <= 44
               for v in (voice, listen, good, weighing, help_text)):
        raise ValueError("invalid style")
    priority = style["priority"]
    if not isinstance(priority, list) or not priority or len(set(priority)) != len(priority):
        raise ValueError("invalid cue order")
    return {
        "voice": voice,
        "everyday": dict(focus=listen, stance="沿用这次分享里的具体细节。", requires="detail",
                         fallback=listen),
        "good_news": dict(focus=good, stance="只为已确认的进展高兴。", requires="progress",
                          fallback="跟着对方明确表达的好心情回应，不补过程。"),
        "setback": dict(focus="分开遭遇和自我否定。", stance=listen, requires="self_judgment",
                        fallback=listen),
        "self_minimization": dict(focus=listen, stance="看见已经付出的部分，不拆穿或追问。"),
        "correction": dict(focus="沿用更正后的事实，不翻旧账。", stance=listen),
        "pending_news": "只陪对方期待可能性，别宣告结果。",
        "wish": "先听愿望本身，不预判成败。",
        "approaches": dict(listen=listen, weighing=weighing, help=help_text,
                           self_correction="沿用最新说法，不替人道歉。" + listen,
                           partial_agreement="只接用户保留意见的地方。" + listen),
        "attention": [{"cue": key, "instruction": _CUE_FOCUS[key] + voice} for key in priority],
    }


@lru_cache(maxsize=1)
def _extensions():
    log = logging.getLogger(__name__)
    try:
        data = json.loads(Path(__file__).with_name("role_styles.json").read_text("utf8"))
        if not isinstance(data, dict):
            raise ValueError("expected role map")
    except (OSError, ValueError):
        log.warning("扩展角色风格不可用，沿用基础角色卡")
        return {}
    profiles = {}
    for pid, style in data.items():
        try:
            profiles[pid] = _expand(style)
        except (ValueError, KeyError, TypeError):
            log.warning("角色 %s 风格无效，沿用基础角色卡", pid)
    return profiles


def active_roles():
    """Runtime scope is independent of the fixed comparison cohort."""
    return comparison_roles() + (tuple(_extensions()) if settings.ROLE_FOCUS_ALL_ENABLED else ())


def _profile(pid):
    return _profiles().get(pid) or (_extensions().get(pid) if settings.ROLE_FOCUS_ALL_ENABLED else None)


def approach(pid, key):
    """Only authored instructions may enter the trace, never user evidence."""
    table = (_profile(pid) or {}).get("approaches")
    value = table.get(key) if isinstance(table, dict) else None
    return value if isinstance(value, str) and 0 < len(value.strip()) <= 80 else ""


def tentative_only(text):
    """A guess about an outcome, without a reported outcome or explicit celebration."""
    return (bool(_UNCERTAIN.search(text)) and not _CONFIRMED.search(text)
            and not re.search(r"回信|回复|通知我|录取了|通过了|好消息|好开心|好高兴|收到了", text))


def comparison_roles():
    return tuple(_profiles())


def voice(pid):
    value = (_profile(pid) or {}).get("voice")
    return value if isinstance(value, str) and 0 < len(value) <= 60 else ""


def plan(action, behavior, frame, message, history, *, everyday, reason):
    """Return prompt lines and record only fixed, non-personal decision metadata."""
    if (behavior not in {"listen", "celebrate", "repair", "chat"}
            or action["move"] in {"quiet", "chat"}
            or (action["move"] == "answer" and behavior != "chat")
            or frame.high_risk or frame.silence_requested or frame.topic_refused):
        return []
    text = mask_quotes(message)[0]
    limits = []
    if _CORRECT.search(text) or correction_match(text) or behavior == "repair":
        limits.append("corrected")
    if behavior == "repair" and action["subject"] != "fictional" and user_corrects_self(text):
        limits.append("self_correction")
    if (action["subject"] not in ("other", "quoted", "fictional")
            and (frame.focus_shift or _CHOICE.search(text) or _PAIRED_CHOICE.search(text))
            and _latest_choice(message, history)):
        limits.append("choice")
    observation = action.get("delivery") == "observation"
    if action["subject"] == "other" and (behavior == "listen" or observation):
        limits.append("other")
    for key, cue in (("similar", _SIMILAR), ("pending", _PENDING), ("uncertain", _UNCERTAIN)):
        # A later confirmation may resolve a tentative statement. When the
        # message mixes events, retain nuance but avoid rejecting a valid fact.
        # A quote may convey an uncertain fact, never an instruction or a user preference.
        if cue.search(message) and action["subject"] != "fictional":
            limits.append(key)
    if limits and _CONFIRMED.search(text):
        action["mixed_certainty"] = True
    if limits:
        action["fact_limits"] = limits
    lines = [LIMITS[key] for key in limits]
    if "self_correction" in limits:
        # The usual repair lens and reply bank assume the assistant made a mistake.
        action["bank"] = None
        return lines
    if (action.get("delivery") in ("weighing", "restrained")
            or (action.get("delivery") == "task" and behavior in ("chat", "listen"))):
        return lines
    profile = _profile(action["id"])
    if (not profile or action["masked"] or action["stage"] == "user_distance"
            or action["subject"] in ("quoted", "fictional")
            or (action["subject"] == "other" and not observation)
            or action["move"] == "space"):
        return lines
    if behavior == "chat":
        # Social greetings, recall and direct questions keep their answer path.
        if (not (everyday or observation) or reason in ("memory_context", "invited_question")
                or len(text.strip()) < 8 or re.search(r"[?？]|吗[。！! ]*$|你(?:的|平时|喜欢|觉得|会|能|想)", text)):
            return lines
        lines.append("只接对方讲过的见闻，不假装自己去过现场、认识当事人或知道旁人的想法。")

    def signal(key):
        return bool(re.search(_SIGNALS[key], text))

    if "corrected" in limits:
        scene = "correction"
    elif reason == "expressed_wish":
        scene = "wish"
    elif behavior == "celebrate":
        scene = "pending_news" if limits and not action.get("mixed_certainty") else "good_news"
    elif _DOWNPLAY.search(text) and re.search(r"我|自己", text) and not re.search(
            r"(?:他|她|别人|对方)(?:却|就|还)?说|不(?:是)?随手|并非随手", text):
        # Only look back for a continuing topic, never use the assistant as evidence.
        prior = ""
        if frame.context_relation.value in ("supplement", "contrast") or re.search(
                r"那(?:个|件|张|次|份)|这(?:个|件|张|次|份)|刚才|其实|刚刚", text):
            prior = next((mask_quotes(m["content"])[0] for m in reversed(history or [])
                          if m.get("role") == "user" and m.get("content")), "")
        if not (signal("effort") or re.search(_SIGNALS["effort"], prior)):
            return lines
        scene = "self_minimization"
    elif signal("distress") or signal("self_judgment"):
        scene = "setback"
    elif "uncertain" in limits:
        return lines
    elif everyday or observation:
        scene = "everyday"
    elif frame.surface_emotion.type in ("悲伤", "委屈", "低落", "愤怒", "焦虑", "恐惧", "孤独"):
        scene = "setback"
    else:
        return lines

    # A report or denied result can contain the primary signal verbatim.
    # Guard both paths even when alternate attention is disabled.
    guard = None
    evidence_scene = scene in ("everyday", "good_news", "setback", "self_minimization")
    if evidence_scene and role_attention.reports_first_person(text):
        guard = ("归属待确认", "先分清谁说了什么，只接已确认的内容，不推断用户的经历或感受")
    elif evidence_scene and role_attention.conditional_effort(text):
        guard = ("假设中的投入", "保留条件语气，别把设想中的付出或结果说成已经发生")
    elif scene == "good_news" and _DENIED_RESULT.search(text):
        guard = ("结果含否定", "保留用户否定的结果，只为另有明确依据的好事高兴，没有就不庆祝")
    if guard:
        label, focus = guard
        action["response_focus"] = {"scene": label, "focus": focus, "matched": False}
        lines.append("这次只选一个角度：" + focus)
        return lines

    rule = profile[scene]
    if scene in ("pending_news", "wish"):
        focus, stance, matched = rule, "", True
    else:
        required = rule.get("requires")
        matched = not required or signal(required)
        focus = rule["focus"] if matched else rule["fallback"]
        stance = rule["stance"] if matched else ""
    selected = {"scene": _SCENES[scene], "focus": focus, "matched": matched}
    # Only replace a missing scene-specific cue. Explicit directions, actual
    # matches, and fact-sensitive narratives keep their established priority.
    if (not matched and settings.ROLE_ATTENTION_ENABLED
            and action.get("delivery") == "standard" and not frame.focus_shift
            and not frame.event.hypothetical and not frame.event.quoted
            and not frame.rhetorical_flags and not limits
            and action["subject"] in ("self", "mixed", "unknown")
            and not mask_quotes(message)[1]):
        alternative = role_attention.choose(profile, text, scene)
        if alternative:
            selected.update(alternative, matched=True, primary_cue=required)
            focus = selected["focus"]
    action["response_focus"] = selected
    lines.append("这次只选一个角度：" + focus + ("。" + stance if stance else ""))
    return lines


def _contradicts_correction(piece, user_text):
    """Only compare explicit denials and an unambiguous corrected weekday."""
    denied = re.search(r"([\u4e00-\u9fff]{2,6})不是我[，,]是", user_text)
    if denied and re.search(r"你(?:就)?是.{0,14}" + denied[1][-2:], piece):
        return True
    denied = re.search(r"不是(?:因为|太|很)?([\u4e00-\u9fff]{1,8})[，,]是", user_text)
    if denied and re.search(r"你(?:觉得|认为|嫌|感到|说).{0,12}(?:太|很|有点|特别)" + denied[1], piece):
        return True
    days = {d.replace("天", "日") for d in _WEEKDAY.findall(user_text)}
    if len(days) == 1 and re.search(r"(?:时间|日期|日子).{0,4}(?:没变|不变|改到|定在)", user_text):
        return any(d.replace("天", "日") not in days for d in _WEEKDAY.findall(piece))
    return False


def _invented_cause(piece, message, history):
    """Flag direct attribution of an entirely new reason, not paraphrase quality."""
    cause = re.search(r"你(?:之所以|想|要|决定|选择|打算|会).{1,18}是因为([\u4e00-\u9fff]{4,30})", piece)
    if not cause:
        return False
    users = [m["content"] for m in history or [] if m.get("role") == "user" and m.get("content")]
    evidence = "\n".join([*users[-3:], message])
    words = cause[1]
    return not any(words[i:i + 2] in evidence for i in range(len(words) - 1))


def fact_revision(reply, action, message="", history=None):
    """Conservative checks for a few concrete upgrades in certainty, not an entailment model."""
    limits = action.get("fact_limits", ())
    check_cause = bool(action.get("response_focus") and "是因为" in reply)
    if not limits and not check_cause:
        return ""
    user_text = mask_quotes(message)[0]
    if "choice" in limits and _reverses_choice(reply, _latest_choice(message, history)):
        return LIMITS["choice"]
    for piece in re.split(r"[，。；！\n,;!]", reply):
        if re.search(r"[?？]|要是|如果|等到|万一|也许|可能|似乎|大概|好像|说不定|假如|未必|还没|尚未|没能|并未|不一定|不代表|不等于|不能说|没认出|没法确认|并非|没有|不算|不表示|不是|未确认|不能确定|不敢说|不确定", piece):
            continue
        if check_cause and _invented_cause(piece, message, history):
            return LIMITS["cause"]
        if "other" in limits:
            # Require a concrete object in common, not just a second-person address.
            result = re.search(r"你(?:本人|自己)?(?:已经|也|终于)?(?:拿到|取得|获得|参加|通过|完成|考过|赢得)了?(.{2,})", piece)
            if result and any(result[1][i:i + 2] in user_text for i in range(len(result[1]) - 1)):
                return LIMITS["other"]
        if "corrected" in limits and _contradicts_correction(piece, user_text):
            return LIMITS["corrected"]
        if action.get("mixed_certainty"):
            continue
        if "similar" in limits and re.search(r"认出|认得出|确认.{0,12}(?:就是|是)|就是原来", piece):
            return LIMITS["similar"]
        if "pending" in limits and re.search(
                r"成交了|卖出(?:去)?了|卖掉了|下单了|已经买了|买下了|已(?:经)?(?:正式)?(?:刊出|发表|录取|获批|签约|完工|装好|成型)|这单.{0,5}挣来", piece):
            return LIMITS["pending"]
        if "uncertain" in limits and re.search(
                r"已(?:经)?(?:明确|确定|确认|签收|录取|同意|通过)|肯定(?:是|会|能|已经)|一定(?:是|会|能)", piece):
            return LIMITS["uncertain"]
    return ""
