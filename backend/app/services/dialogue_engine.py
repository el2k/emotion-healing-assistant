"""Per-turn dialogue planning. Never grant permissions from persona data or model output."""
import logging
import re

from ..config import settings
from . import relationship, response_focus, semantic_understanding as semantic
from .personality_engine.loader import load_personality

log = logging.getLogger(__name__)

# The model only supplies bounded signals. Quoted text, names, event descriptions,
# permissions and corrections are never copied from a model into system instructions.
def interpret(text, history, previous, emotion):
    base = {k: emotion.get(k) for k in ("emotion_type", "score", "dialogue_act")}
    hints = emotion.get("semantic")
    if isinstance(hints, dict):
        safe = {}
        subject = hints.get("subject")
        if isinstance(subject, dict) and isinstance(subject.get("kind"), str):
            safe["subject"] = {"kind": subject["kind"]}
        if isinstance(hints.get("rhetorical_flags"), list):
            safe["rhetorical_flags"] = [x for x in hints["rhetorical_flags"][:4] if isinstance(x, str)]
        base["semantic"] = safe
    try:
        local = semantic.parse(text, history, previous, {**base, "semantic": None})
        if base.get("semantic"):
            if local.subject.kind.value != "unknown":
                base["semantic"].pop("subject", None)
            return semantic.merge_model_payload(local, base["semantic"], text)
        return local
    except (ValueError, TypeError, AttributeError, IndexError, KeyError):
        log.warning("语义分析降级，继续使用基础策略", exc_info=False)
        return None


def profile(pid):
    if not settings.DIALOGUE_ENGINE_V3 or not settings.ROLE_CARDS_ENABLED:
        return None
    try:
        return load_personality(pid)
    except (KeyError, OSError, ValueError):
        log.warning("角色 %s 人格数据不可用，回退基础卡", pid)
        return None


def masked(frame):
    return any(f.value in ("sarcasm", "forced_positive", "masking") for f in frame.rhetorical_flags)


def _open_share(frame, *, chat=False):
    """Neutral, low-information listening turns need room for ordinary conversation.

    Neither lightheartedness nor distress can be inferred from a neutral label.
    Only vary expression here. Advice and question permissions stay with policy.
    """
    return (frame.surface_emotion.type in ("中性", "平静")
            and (frame.subject.kind.value in ("unknown", "self")
                 or (chat and frame.subject.kind.value == "mixed"))
            and frame.communicative_intent.value in ("listen", "share", "chitchat")
            and not (frame.rhetorical_flags or frame.focus_shift or frame.high_risk
                     or frame.explicit_wills or frame.silence_requested or frame.topic_refused)
            and frame.advice_preference.value == frame.question_preference.value == "unknown")


def choose_move(card, frame, message, prior, same_topic, preferences):
    """Context and novelty outrank the editor's soft preferences. No turn modulo."""
    b, t = card.behavior_preferences, card.traits
    if frame.focus_shift:
        return "reflect"
    scores = {"notice": b.notice + .08 * t.conscientiousness,
              "reflect": b.reflect + .08 * t.emotional_sensitivity,
              "side": b.express_opinion + .16 * t.extraversion,
              "space": b.give_space - .23 + .08 * t.restraint,
              "connect": b.share_perspective + .08 * t.openness}
    for i, name in enumerate(preferences):
        scores[name] += .17 / (i + 1)
    if not same_topic:
        scores.pop("connect")
    elif frame.context_relation.value in ("supplement", "contrast") or len(message) > 20:
        scores["connect"] += .48
    if same_topic and len(message) <= 9:
        scores["space"] += .17
    if re.search("我最难受|让我难过|真正介意|我在意的是", message):
        scores["reflect"] += .72
    if masked(frame) or frame.subject.kind.value in ("other", "quoted"):
        scores["notice"] += .54
    elif frame.subject.kind.value == "mixed":
        # The subject guard below handles attribution. A multi-person event by
        # itself should not make every character lead with a factual recap.
        scores["notice"] += .08 * t.conscientiousness
        scores["reflect"] += .12 * t.emotional_sensitivity
        scores["side"] += .14 * t.directness
    if _open_share(frame) and not same_topic:
        # Let outgoing speakers react in their own voice instead of inferring feelings.
        scores["side"] += .32 * t.extraversion
        scores["reflect"] -= .22
    if frame.communicative_intent.value == "vent":
        scores["side"] += .22
    if same_topic and prior.get("last_move") in scores:
        scores[prior["last_move"]] -= .48
    return max(scores, key=scores.get)


_SUBJECT = {
    "other": "事件主体可能是他人。区分那个人的遭遇和用户对此的感受。",
    "mixed": "这句话涉及多个人，分别核对谁经历了什么，别把责任移给用户。",
    "quoted": "引文只属于说话的人，不能据此认定用户有同一需求。",
    "fictional": "按虚构或假设情境处理，不写成用户经历。",
    "unknown": "事件主体尚不清楚，措辞留有余地。",
}


def enrich(card, frame, message, prior, state, decision, history):
    """Select a small amount of relevant character detail, never a full JSON dump."""
    action = decision["card"]
    move = action["move"]
    behavior = decision["behavior"]
    state["last_move"] = move
    state["last_subject"] = frame.subject.kind.value
    state["last_emotion"] = frame.surface_emotion.type
    rel = relationship.observe(prior, message, frame)
    stage = rel["stage"]
    state["relationship"] = {key: rel[key] for key in relationship.STATE_FIELDS}
    state["distance"] = rel["distance"]
    action["stage_reason"] = rel["reason_code"]
    action["stage_changed"] = rel["changed"]
    action["engine"] = 3
    action["stage"] = stage
    action["subject"] = frame.subject.kind.value
    action["masked"] = masked(frame)
    action["focus_shift"] = frame.focus_shift
    action["one_sentence"] = (behavior == "help" and bool(re.search(
        r"(?:写|拟|回|给我|说|编|来)(?:个|一条)?一句(?:话)?|(?:写|整理|改|总结|润色)成一句|一句话(?:回复|回|怎么)", message))
        and not re.search("分别|各写|再解释|并解释|多个版本", message))
    if move == "quiet":
        return ""
    lines = ["【本轮角色表达】以下只决定表达方式，不增添事实，也不改变本轮权限。"]
    cog = card.cognition
    if settings.RESPONSE_FOCUS_ENABLED:
        lines.extend(response_focus.plan(action, behavior, frame, message, history,
                                         everyday=_open_share(frame, chat=behavior == "chat"),
                                         reason=decision.get("reason")))
    if "self_correction" in action.get("fact_limits", ()):
        lines.append(card.communication.rhythm)
    elif action.get("response_focus"):
        # A selected focus replaces the default scene instructions, never the
        # subject, correction, permission or relationship constraints below.
        if action["response_focus"]["scene"] == "日常分享":
            lines.append("只借用口吻，不引入其他话题：" + card.communication.vocabulary)
    elif behavior == "repair":
        lines.append(cog.mistake_admission)
    elif behavior == "celebrate":
        lines.append(card.emotion_expression.user_good_news)
    elif action["one_sentence"]:
        lines.append("只转述用户已经说过的事实，用收件人适合的口吻。不能替用户认错、揽责、承诺后续行动，也不能补日期、附件、凭据或占位符，除非用户明确要求。")
    elif behavior == "help":
        lines.append("回应所求，信息不足要说明。" + card.communication.vocabulary)
    elif behavior == "listen":
        if move == "space":
            lines.append(card.communication.silence_style)
        elif _open_share(frame) and move != "answer":
            lines.append("顺着对方的话聊，日常见闻不必引向心理分析。拿不准情绪时不预设喜悲。")
            lines.append("只借用说话的口吻，不引入例子里的话题：" + card.communication.vocabulary)
        else:
            if frame.subject.kind.value == "mixed" and not frame.focus_shift:
                lines.append("按这个角度回应，不复述整件事：" + cog.emotion_reading)
            else:
                lines.append("留意" + cog.first_attention + "。只有用户实际提到时才展开。")
            lines.append(card.communication.rhythm)
    elif behavior == "chat":
        lines.append(card.communication.vocabulary)
        if re.search("你.*(?:喜欢|兴趣|爱好|平时|日常)", message):
            lines.append("仅限虚构角色自己的兴趣：" + "、".join(card.world_knowledge.interests[:2]))
    if move not in ("close", "goodnight") and not action["one_sentence"]:
        lines.append("相处分寸：" + getattr(card.relationship, stage))
    if stage == "user_distance":
        lines.append("保持中性距离，不使用昵称、亲密称呼或熟人式自称。")
    if decision.get("reason") == "invited_question":
        lines.append("按当前指定的话题提一个简短问题，不延伸到其他话题。")
    if frame.subject.kind.value in _SUBJECT:
        lines.append(_SUBJECT[frame.subject.kind.value])
    if frame.focus_shift:
        lines.append("以用户最新强调的部分为唯一焦点，特别留意转折后说了什么。不要猜旁人有何反应，也不重复评论上一件事。")
    if masked(frame):
        lines.append("笑声可能是反讽，别下结论。只接住具体事件，不点评笑声，不说用户在装，不重复边界声明。")
    if behavior == "listen" and frame.subject.kind.value == "other":
        lines.append("不要把他人遭遇改写成『你失业了』『你被责怪』等第二人称经历。")
    # Never truncate the final subject / boundary instructions mid-sentence.
    return "\n".join(lines)


def preview(pid, rhythm, lines):
    """Replay short synthetic user turns without DB access, model calls or writes."""
    from ..emotion import intent, rule_engine
    from . import role_card, dialog_policy
    from .role_card import direction

    card = profile(pid)
    if not (card and settings.DIALOG_POLICY_ENABLED
            and settings.persona_enabled(pid, settings.DIALOG_POLICY_PERSONAS)):
        raise ValueError("该角色未启用第三版引擎，或人格文件不可用")
    prior, history, output = {}, [], []
    for text in lines:
        emotion = rule_engine.analyze(text)
        risks = emotion["high_risk"]
        frame = interpret(text, history, prior, emotion) if not risks else None
        decision, state = dialog_policy.decide(
            text=text, persona_id=pid, intent=intent.explain(text, bool(risks))["intent"],
            emotion_type=emotion["emotion_type"], risks=risks, trajectory={},
            previous_state=prior, frame=frame)
        role_card.plan(pid, text, prior, decision, state, profile=card if frame else None,
                       frame=frame, rhythm=rhythm)
        action = decision.get("card", {})
        context = ""
        if action and frame:
            context = enrich(card, frame, text, prior, state, decision, history)
            if action["move"] != "quiet":
                context += "\n" + direction(action, [])
        output.append({"message": text, "behavior": decision["behavior"],
                       "move": action.get("move"), "subject": action.get("subject"),
                       "stage": action.get("stage"), "distance": state.get("distance"),
                       "stage_reason": action.get("stage_reason"), "kb": decision.get("kb"),
                       "response_focus": action.get("response_focus"),
                       "fact_limits": action.get("fact_limits", []),
                       "mixed_certainty": action.get("mixed_certainty", False),
                       "irony": action.get("masked"), "question": decision["allow_question"],
                       "advice": decision["allow_advice"], "context": context})
        history.append({"role": "user", "content": text})
        prior = state
    return {"results": output, "focus": card.cognition.first_attention,
            "values": card.personality.core_values, "examples": len(card.dialogue_examples),
            "traits": card.traits.model_dump(exclude={"notes"}),
            "stages": card.relationship.model_dump(exclude={"boundaries"}),
            "weights": card.behavior_preferences.model_dump(exclude={"notes"})}


def situation_examples(card, decision, text):
    """Prefer the same speech act and scene. Never sample a random story."""
    action = decision["card"]
    behavior = decision["behavior"]
    if (action.get("fact_limits") or action["move"] in ("space", "quiet") or action["masked"]
            or action["subject"] in ("other", "mixed", "fictional", "quoted")
            or re.search("记住|记得|上次|之前说", text)):
        return []
    from .llm_reply import _policy_violation
    situation = {"repair": "correction", "celebrate": "good_news",
                 "chat": "daily_chat", "listen": "setback"}.get(behavior)
    if decision["reason"] in ("explicit_listen", "explicit_no_question"):
        situation = "reject_advice"
    for demo in card.dialogue_examples:
        if demo.situation != situation:
            continue
        turns = [turn.model_dump(mode="json") for turn in demo.turns]
        for i in range(0, len(turns), 2):
            cue, reply = turns[i:i+2]
            # Retrieve a single matching exchange, not the whole unrelated storyline.
            if _policy_violation(reply["content"], decision):
                continue
            tokens = re.findall(r"[\u4e00-\u9fff]{2,}", cue["content"])
            hits = {w[j:j+2] for w in tokens for j in range(len(w)-1) if w[j:j+2] in text}
            if len(hits) < 2:
                continue
            if re.search("你说，我听|这份.*被听见|那就让这|一定会|保证你", reply["content"]):
                continue
            return [{"id": demo.id, "scene": "同类语气示范", "turns": [cue, reply]}]
    return []
