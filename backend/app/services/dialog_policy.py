# -*- coding: utf-8 -*-
"""角色的共享对话决策。

只根据已提交状态、当前用户原话和上游识别结果做本地规则判断，不调用模型。
高风险与纯图片先于角色策略；其余角色是否启用由管线白名单决定。
"""
from __future__ import annotations

import re
from copy import deepcopy

from ..config import settings
from .response_focus import tentative_only
from . import turn_plan
from .semantic_understanding.rules import (
    DECLINED_TASK, asks_definition, asks_method, correction_match, mask_quotes, mask_reported_wills,
    reports_help, reports_opinion, user_corrects_self,
)

PILOT_PERSONAS = frozenset({"yui", "nuan"})

_DEFAULT_STATE = {
    "version": 1,
    "topic": "general",
    "advice_preference": "unknown",
    "question_preference": "unknown",
    "last_behavior": None,
    "correction": None,
}

_CLOSE_RE = re.compile(r"先聊到这|不想聊了|结束聊天|下次再聊|今天先这样|不用回答了|晚安")
_SWITCH_RE = re.compile(r"换个话题|换话题|聊点别的|不说这个了|换个别的聊")
_REPAIR_RE = re.compile(r"刚刚?说错|刚才说错|我说错了|更正一下|纠正一下|你(?:误会|理解错|听错|搞错|弄错)|我.{0,6}(?:反讽|说反话)")
_QUOTE_RE = re.compile(r"[“「『‘\"](.*?)[”」』’\"]")
_DOUBLE_NEG_ADVICE_RE = re.compile(r"并不是不想听建议|不是不需要建议|并非不想听建议")
_FRUSTRATION_RE = re.compile(r"倒霉|被说|被骂|被批|被怼|搞砸|失败|难过|委屈|烦|累|惨|吐槽|不顺")
_CONTINUING_RE = re.compile(r"我(?:最|更|真正|其实|一直)?在意的|让我(?:在意|难受|介意)的|尤其是|更让人|还有一点|更何况|偏偏|明明|光是.{1,12}就")
_NEW_RESULT_RE = re.compile(r"好消息|好开心|好高兴|终于成功|通过[啦了]|拿到[了]?\s*offer|解决了|搞定了", re.I)

# 位置也参与决策：同一句里以最后一项明确意愿为准。
_ADVICE_ALLOW = (
    r"(?:愿意|现在想)听(?:听)?(?:办法|方案|建议)", r"帮我(?:理清|分析|改|润色)",
    r"想知道怎么", r"怎么(?:问|说|描述|表达|处理|回复)",
    r"现在想听", r"(?<!不)想听建议", r"帮我想", r"帮我选", r"帮我找", r"帮我写", r"帮我拟",
    r"帮我讲", r"给我讲讲", r"讲讲", r"请给我一句", r"给我一句", r"给我写", r"写一句",
    r"给我.{0,5}建议", r"怎么办", r"怎么提", r"如何", r"出个主意",
    r"想想办法", r"有没有办法", r"怎么才能", r"教我",
)
_ADVICE_DECLINE = (
    DECLINED_TASK,
    r"不想听.{0,5}(?:方案|办法)", r"陪我吐槽", r"不代表[^，。！？,!?]{0,12}建议",
    r"不需要.{0,5}建议", r"不用.{0,7}建议", r"别给.{0,3}建议", r"别提.{0,3}建议",
    r"不要.{0,5}建议", r"不想听建议", r"不想.{0,3}建议", r"别.{0,3}支招",
    r"不要.{0,3}支招", r"不想知道怎么办", r"不想.{0,6}怎么办", r"不需要.{0,6}办法",
    r"不用.{0,6}办法", r"只想.{0,4}吐槽", r"就想.{0,4}吐槽", r"只想说说",
    r"(?:^|[，。！,!\s]|我)(?:现在|今天|有点)?(?:不太想|不想|不愿意)说话", r"不用回我", r"只想静一静", r"(?<!不)想静一静", r"(?<!不)想安静", r"想一个人待着",
    r"(?<!不)想静静", r"别说话", r"不用说话", r"让我静一静",
    r"先听我说", r"听我说就好", r"听我说", r"算了",
)
_QUESTION_DECLINE = (
    r"别.{0,3}问", r"不要.{0,3}问", r"不用.{0,4}问", r"不想.{0,3}问",
    r"别.{0,3}反问", r"不要.{0,3}反问", r"先让我说", r"不用回答问题",
)
_QUESTION_ALLOW = (r"可以问", r"你问吧", r"问我吧", r"随便问")

_TOPIC_WORDS = (
    ("工作", ("开会", "主管", "同事", "加班", "汇报", "署名", "工作", "职场")),
    ("面试", ("面试", "offer", "入职")),
    ("学业", ("考试", "论文", "课程", "导师", "学习")),
    ("编程", ("接口", "代码", "程序", "报错", "调试")),
    ("关系", ("朋友", "恋人", "伴侣", "家人", "父母")),
    ("睡眠", ("睡不着", "失眠", "睡觉", "熬夜")),
    ("娱乐", ("笑话", "游戏", "电影", "音乐")),
)


def _clean_state(previous_state: dict | None) -> dict:
    state = deepcopy(_DEFAULT_STATE)
    if isinstance(previous_state, dict):
        for key in state:
            value = previous_state.get(key)
            if value is None and key not in ("last_behavior", "correction"):
                continue
            if key in ("advice_preference", "question_preference"):
                if value not in ("unknown", "allowed", "declined"):
                    continue
            state[key] = value
        # Crisis and image turns bypass enrichment. Keep existing boundaries.
        if isinstance(previous_state.get("relationship"), dict):
            state["relationship"] = deepcopy(previous_state["relationship"])
        if previous_state.get("distance") == "reserved":
            state["distance"] = "reserved"
    return state


def _without_quotes(text: str) -> str:
    """引述的求助不是用户本人的当前请求。"""
    return _QUOTE_RE.sub("，", text or "")


def _last_preference(text: str, allow: tuple[str, ...], decline: tuple[str, ...],
                     allow_value: str = "allowed") -> tuple[str | None, int]:
    """按分句位置取最后一项明确意愿；否定范围内的嵌套命中不生效。"""
    double_neg = [(m.start(), m.end()) for m in _DOUBLE_NEG_ADVICE_RE.finditer(text)]
    decline_spans = []
    masked = _DOUBLE_NEG_ADVICE_RE.sub(lambda m: "，" * len(m.group(0)), text)
    for pattern in decline:
        for match in re.finditer(pattern, masked):
            decline_spans.append((match.start(), match.end()))
    allow_spans = []
    for pattern in allow:
        for match in re.finditer(pattern, text):
            start, end = match.start(), match.end()
            if any(ds <= start and end <= de for ds, de in decline_spans):
                continue
            allow_spans.append((start, end))
    events = [(start, "declined") for start, _end in decline_spans]
    events += [(start, allow_value) for start, _end in allow_spans]
    events += [(start, "allowed") for start, _end in double_neg] if allow_value == "allowed" else []
    if not events:
        return None, -1
    events.sort(key=lambda item: item[0])
    return events[-1][1], events[-1][0]


def _topic(text: str, fallback: str) -> str:
    for topic, words in _TOPIC_WORDS:
        if any(word in text for word in words):
            return topic
    return fallback


def _is_direct_composition(text: str) -> bool:
    return any(word in text for word in (
        "一句", "一段话", "笑话", "文案", "回同事", "回主管", "写一句", "道歉",
        "选个办法", "想个办法", "天文", "帮我写", "帮我拟",
    ))


def _is_explicit_close(text: str) -> bool:
    for match in _CLOSE_RE.finditer(text):
        prefix = text[max(0, match.start() - 10):match.start()]
        if re.search(r"没|没有|未|不是|他|她|对方|别人", prefix):
            continue
        return True
    return False


def _recent_question_streak(recent_replies: list[str]) -> int:
    count = 0
    for reply in reversed(recent_replies or []):
        if "？" in (reply or "") or "?" in (reply or ""):
            count += 1
        else:
            break
    return count


def decide(*, text: str, persona_id: str, intent: str, risks: list | None,
           emotion_type: str | None, trajectory: dict | None,
           previous_state: dict | None = None, recent_replies: list[str] | None = None,
           image_only: bool = False, dialogue_act: str | None = None, frame=None) -> tuple[dict, dict]:
    """返回 ``(decision, next_state)``；两者均可直接 JSON 序列化。"""
    text = text or ""
    recent_replies = list(recent_replies or [])
    state = _clean_state(previous_state)
    trajectory = trajectory or {}
    high_risk = bool(risks)

    if high_risk:
        decision = {
            "version": 1, "behavior": "crisis", "allow_advice": False,
            "allow_question": False, "kb": False, "action_kind": "crisis",
            "reason": "high_risk_override", "reply_source": "template",
            "motion": "still", "persona_behavior": "safety_first",
        }
        decision["next_state"] = deepcopy(state)
        return decision, state

    if image_only:
        decision = {
            "version": 1, "behavior": "image", "allow_advice": False,
            "allow_question": False, "kb": False, "action_kind": None,
            "reason": "image_only", "reply_source": "template",
            "motion": "nod", "persona_behavior": "fixed_image_reply",
        }
        decision["next_state"] = deepcopy(state)
        return decision, state

    unquoted = mask_quotes(text)[0] if frame is not None else _without_quotes(text)
    own_text = mask_reported_wills(unquoted)
    advice_now, advice_pos = _last_preference(own_text, _ADVICE_ALLOW, _ADVICE_DECLINE)
    question_now, question_pos = _last_preference(
        own_text, _QUESTION_ALLOW, _QUESTION_DECLINE)

    ironic = False
    if frame is not None:
        from .dialogue_engine import masked
        ironic = masked(frame)
        # Only literal user requests may relax a restriction. The semantic model
        # cannot supply explicit_wills. Preserve the last preference in a clause.
        for will in frame.explicit_wills:
            if will.kind == "advice" and will.position > advice_pos:
                advice_now, advice_pos = will.polarity, will.position
            if will.kind == "question" and will.position > question_pos:
                question_now, question_pos = will.polarity, will.position
        if ("建议" in text and "建议" not in own_text
                and re.search(r"(?:但|可|而|可是|但是|不过)我(?:现在|却|倒)?想听[。！! ]*$", own_text)):
            advice_now, advice_pos = "allowed", own_text.rfind("想听")
        if frame.silence_requested and advice_now != "allowed":
            advice_now = question_now = "declined"
        if re.search("我(?:一直)?不喜欢被追问|别再追问", own_text) and question_now != "allowed":
            question_now = "declined"
        if re.search("别给(?:我)?方法|不要给(?:我)?方法", own_text) and advice_now != "allowed":
            advice_now = "declined"

    is_close = _is_explicit_close(own_text)
    is_switch = any(not re.search(r"(?:别|不要|不想|不用)[^，。！？,!?]{0,10}$",
                                  own_text[:m.start()]) for m in _SWITCH_RE.finditer(own_text))
    correction = correction_match(own_text)
    is_repair = bool(_REPAIR_RE.search(own_text) or correction or user_corrects_self(own_text)) and not is_switch

    if is_switch:
        state.update(topic=_topic(own_text, "new_topic"), advice_preference="unknown",
                     question_preference="unknown", correction=None)
    else:
        state["topic"] = _topic(own_text, state["topic"])

    if advice_now:
        state["advice_preference"] = advice_now
    if question_now:
        state["question_preference"] = question_now

    # Retain only a one-turn task marker, never draft text or recipient details.
    drafting = bool(frame and turn_plan.enabled(persona_id) and not ironic
                    and not frame.topic_refused and not frame.silence_requested
                    and turn_plan.draft_request(
                        own_text, isinstance(previous_state, dict) and previous_state.get("draft_role") == persona_id))
    if is_close:
        behavior, reason = "close", "explicit_close"
    elif frame and frame.silence_requested and advice_now != "allowed":
        behavior, reason = "listen", "explicit_quiet"
    elif is_switch:
        behavior, reason = "switch_topic", "explicit_topic_switch"
    elif drafting:
        behavior, reason = "help", "outgoing_draft"
        state["correction"] = None
    elif is_repair:
        behavior, reason = "repair", "user_correction"
        state["correction"] = None
        if correction:
            state["correction"] = {"from": correction[1].strip(), "to": correction[2].strip()}
    elif advice_now == "allowed":
        behavior, reason = "help", "explicit_help"
    elif advice_now == "declined":
        behavior, reason = "listen", "explicit_listen"
    elif question_now == "declined":
        behavior, reason = "listen", "explicit_no_question"
    elif (frame and question_now == "allowed"
          and re.search(r"(?:你可以问我|问我一个|你问吧)", own_text)):
        behavior, reason = "chat", "invited_question"
    elif state["advice_preference"] == "declined" and intent == "求助":
        behavior, reason = "listen", "topic_advice_declined"
    elif frame and re.search("还记得|记住|上次说|之前说", own_text):
        behavior, reason = "chat", "memory_context"
    elif ironic:
        behavior, reason = "listen", "possible_irony"
    elif reports_opinion(unquoted):
        behavior, reason = "listen", "reported_opinion"
    elif asks_definition(unquoted) and state["advice_preference"] != "declined":
        behavior, reason = "help", "definition_request"
    elif (frame and asks_method(unquoted) and not frame.topic_refused
          and state["advice_preference"] != "declined"):
        behavior, reason = "help", "method_request"
    elif frame and frame.focus_shift and "不是" in own_text:
        behavior, reason = "listen", "focus_shift"
    elif (frame and turn_plan.enabled(persona_id) and dialogue_act not in ("repair", "close")
          and turn_plan.weighing(unquoted, frame)):
        behavior, reason = "listen", "weighing"
    elif reports_help(unquoted) and (dialogue_act == "help" or intent == "求助"):
        behavior, reason = "listen", "reported_assistance"
    elif (frame and settings.RESPONSE_FOCUS_ENABLED and intent != "求助" and dialogue_act not in ("repair", "close", "help")
          and re.search(r"我(?:就|只|就是|只是|不过是)?想(?:让|使|要|着).{0,16}(?:开心|高兴|快乐|满意|幸福)", own_text)
          and not _NEW_RESULT_RE.search(own_text)):
        behavior, reason = "listen", "expressed_wish"
    elif (frame and settings.RESPONSE_FOCUS_ENABLED and intent != "求助" and dialogue_act not in ("repair", "close", "help")
          and re.search(r"(?:^|[，。！! ])(?:有个|有个小|一个)?好消息[！!，,：:]", own_text)
          and not re.search(r"但|不过|没能|不敢|[?？]|失望|难过|难受", own_text)):
        behavior, reason = "celebrate", "positive_share"
    elif (frame and not re.search(r"没(?!想到)|未能|不曾|如果|要是|希望|万一|[?？]|吗|难过|失望|但是|并不", own_text)
          and (re.search(r"(?:考试|查成绩|考核|面试|答辩|审核|考评).{0,14}(?:通过了|过啦|合格了)", own_text)
               or (state["last_behavior"] == "celebrate"
                   and re.search(r"高[了出]?.{0,6}分|真的成了|超出.{0,6}分", own_text)))):
        behavior, reason = "celebrate", "positive_share"
    elif _FRUSTRATION_RE.search(own_text):
        behavior, reason = "listen", "frustration_overrides_positive_tone"
    elif (state["last_behavior"] == "listen" and _CONTINUING_RE.search(own_text)
          and not _NEW_RESULT_RE.search(own_text) and intent != "求助"):
        # 对方可能只是在补述前一轮投入的心力；单句情绪分类看不到这层上下文。
        behavior, reason = "listen", "continuing_detail"
    elif dialogue_act in ("listen", "repair", "close", "chat", "celebrate"):
        # This is a bounded signal from the existing analysis call. It cannot grant
        # advice or tool permission, or override an explicit refusal or crisis.
        behavior, reason = dialogue_act, "semantic_act"
        if behavior == "repair":
            state["correction"] = None
    elif (dialogue_act == "help" and state["advice_preference"] != "declined"
          and own_text == text and intent == "求助"):
        behavior, reason = "help", "help_intent"
    elif intent == "分享" or emotion_type in ("喜悦", "感恩"):
        behavior, reason = "celebrate", "positive_share"
    elif intent == "求助" and own_text == text:
        behavior, reason = "help", "help_intent"
    elif intent == "闲聊":
        behavior, reason = "chat", "casual_chat"
    elif intent == "倾诉" or emotion_type in ("悲伤", "焦虑", "愤怒", "恐惧", "孤独", "委屈", "低落"):
        behavior, reason = "listen", "emotional_expression"
    else:
        behavior, reason = "chat", "uncertain_keep_topic"

    if (frame and settings.RESPONSE_FOCUS_ENABLED and behavior == "celebrate"
            and tentative_only(own_text)):
        behavior, reason = "listen", "tentative_outcome"
    recipient_draft = bool(frame and behavior == "help" and turn_plan.enabled(persona_id)
                           and (drafting or turn_plan.recipient_draft(own_text)))
    if recipient_draft:
        state["draft_role"] = persona_id
    direct = recipient_draft or _is_direct_composition(own_text)
    allow_advice = behavior == "help" and not (recipient_draft and state["advice_preference"] == "declined")
    allow_question = False
    if behavior in ("help", "chat") and state["question_preference"] != "declined":
        if _recent_question_streak(recent_replies) < 2:
            # 具体创作/措辞请求直接完成；信息不足或闲聊才留一个轻问题。
            allow_question = behavior == "chat" or not direct
    if behavior in ("listen", "repair", "close", "switch_topic", "celebrate"):
        allow_question = False

    kb = behavior == "help" and allow_advice and not direct
    if persona_id == "yui" and behavior == "celebrate":
        persona_behavior, motion = "playful_celebrate", "clap"
    elif persona_id == "nuan" and behavior == "celebrate":
        persona_behavior, motion = "quiet_celebrate", "smile"
    else:
        persona_behavior = {
            "listen": "attentive_listen", "help": "complete_request",
            "repair": "accept_correction", "close": "respect_close",
            "switch_topic": "follow_new_topic", "chat": "casual_response",
        }.get(behavior, behavior)
        motion = {
            "listen": "nod", "help": "nod", "repair": "nod", "close": "rest",
            "switch_topic": "smile", "chat": "smile", "celebrate": "smile",
        }.get(behavior, "still")

    state["last_behavior"] = behavior
    decision = {
        "version": 1,
        "behavior": behavior,
        "allow_advice": allow_advice,
        "recipient_draft": recipient_draft,
        "allow_question": allow_question,
        "kb": kb,
        "action_kind": None,
        "reason": reason,
        "reply_source": None,
        "motion": motion,
        "persona_behavior": persona_behavior,
        # Keep the raw classifier in the trace, but never send a contradictory
        # request for help to generation after a refusal has won arbitration.
        "effective_intent": {"help": "求助", "listen": "倾诉", "celebrate": "分享",
                             "repair": "纠正", "close": "结束", "switch_topic": "换题",
                             "chat": "闲聊"}.get(behavior, intent),
        "preference_positions": {"advice": advice_pos, "question": question_pos},
        "length": "short" if behavior in ("listen", "repair", "close", "switch_topic", "celebrate") else "normal",
    }
    decision["next_state"] = deepcopy(state)
    return decision, state


def behavior_prompt(decision: dict) -> str:
    """把决定翻译成不冲突的生成约束；篇幅由 length_hint 单独控制。"""
    behavior = decision.get("behavior")
    lines = [f"【本轮行为】{behavior}（{decision.get('persona_behavior', '')}）。"]
    if decision.get("reason") == "definition_request":
        lines.append("直接解释用户问的概念，限于定义，不额外给行动建议。")
    elif behavior == "listen":
        lines.append("只用对方亲口讲出的细节，不补写地点、动作、目击过程或心声。默默遵守边界，省去“我在听、不给建议”等表态。")
    elif behavior == "help":
        lines.append("优先直接完成用户本轮的具体请求，不强推无关工具。")
    elif behavior == "repair":
        lines.append("采用用户纠正后的主体或事实，不沿用旧说法。分清用户自己改口和你先前说错，不追问。")
    elif behavior == "switch_topic":
        lines.append("进入用户指定的新话题，不继续旧话题，不沿用旧话题的禁止事项。")
    elif behavior == "close":
        lines.append("简短温和收尾，不追加问题、建议或挽留。")
    elif behavior == "celebrate":
        if (decision.get("card") or {}).get("response_focus"):
            lines.append("只为用户明确分享的好消息高兴，不强行总结过程。")
        elif decision.get("persona_behavior") == "playful_celebrate":
            lines.append("先庆祝，再用一句轻快俏皮的话回扣用户说出的具体进展，不追问。")
        else:
            lines.append("用角色自己的语气庆祝具体结果，不虚构背后的努力，不追问。")
    if decision.get("recipient_draft"):
        lines.append("只交付可直接发送的正文，不追问用户。若需收件人确认，优先用请求句。")
    elif not decision.get("allow_question", False):
        lines.append("本轮不要提出任何问题，包括反问和『愿意说说吗』式邀请。")
    if not decision.get("allow_advice", False) and behavior != "crisis":
        lines.append("本轮不要提供方法、步骤、练习或行动建议。")
    if behavior in ("listen", "celebrate"):
        lines.append("直接接话，不必先摘抄原句、复读数字或概括经过。分清相似与相同、意向与结果，保留原话的确定程度。")
    return "\n".join(lines)
