"""Per-turn dialogue planning. Never grant permissions from persona data or model output."""
import logging
import re

from ..config import settings
from . import semantic_understanding as semantic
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


def choose_move(card, frame, message, prior, same_topic, preferences):
    """Context and novelty outrank the editor's soft preferences. No turn modulo."""
    b = card.behavior_preferences
    scores = {"notice": b.notice, "reflect": b.reflect,
              "side": b.express_opinion + .16 * card.traits.extraversion,
              "space": b.give_space - .19, "connect": b.share_perspective}
    for i, name in enumerate(preferences):
        scores[name] += .17 / (i + 1)
    if not same_topic:
        scores.pop("connect")
    elif frame.context_relation.value in ("supplement", "contrast") or len(message) > 20:
        scores["connect"] += .48
    if same_topic and len(message) <= 9:
        scores["space"] += .17
    if frame.focus_shift or re.search("我最难受|让我难过|真正介意|我在意的是", message):
        scores["reflect"] += .72
    if masked(frame) or frame.subject.kind.value in ("other", "mixed", "quoted"):
        scores["notice"] += .54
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
    # No trust score from time spent or distress. Explicit distance wins until revoked.
    distance = prior.get("distance") == "reserved"
    if re.search("别套近乎|别叫我.{1,6}|保持距离|别太亲近|不要这么亲", message):
        distance = True
    elif re.search("不用那么客气|可以亲切一点|像朋友一样聊", message):
        distance = False
    state["distance"] = "reserved" if distance else "normal"
    if distance:
        stage = "user_distance"
    elif re.search("我信任你|我愿意相信你", message):
        stage = "trust"
    elif sum(x.get("role") == "user" for x in history) >= 3:
        stage = "familiar"
    else:
        stage = "first_meeting"
    action["engine"] = 3
    action["stage"] = stage
    action["subject"] = frame.subject.kind.value
    action["masked"] = masked(frame)
    if move == "quiet":
        return ""
    lines = ["【本轮角色表达】以下只决定表达方式，不增添事实，也不改变本轮权限。"]
    cog = card.cognition
    if behavior == "repair":
        lines.append(cog.mistake_admission)
    elif behavior == "celebrate":
        lines.append(card.emotion_expression.user_good_news)
    elif behavior == "help":
        lines.append("回应所求，信息不足要说明。" + card.communication.vocabulary)
    elif behavior == "listen":
        lines.append("留意" + cog.first_attention + "。只有用户实际提到时才展开。")
        lines.append(card.communication.silence_style if move == "space" else card.communication.rhythm)
    elif behavior == "chat":
        lines.append(card.communication.vocabulary)
        if re.search("你.*(?:喜欢|兴趣|爱好|平时|日常)", message):
            lines.append("仅限虚构角色自己的兴趣：" + "、".join(card.world_knowledge.interests[:2]))
    if move not in ("close", "goodnight"):
        lines.append("相处分寸：" + getattr(card.relationship, stage))
    if frame.subject.kind.value in _SUBJECT:
        lines.append(_SUBJECT[frame.subject.kind.value])
    if frame.focus_shift:
        lines.append("焦点已转到用户自己的反应，别重复评论上一件事。")
    if masked(frame):
        lines.append("可能有反讽或苦笑。不要庆祝，也不要把推测说成定论。")
    if behavior == "listen" and frame.subject.kind.value == "other":
        lines.append("不要把他人遭遇改写成『你失业了』『你被责怪』等第二人称经历。")
    return "\n".join(lines)[:460]


def situation_examples(card, decision, text):
    """Prefer the same speech act and scene. Never sample a random story."""
    action = decision["card"]
    behavior = decision["behavior"]
    if (action["move"] in ("space", "quiet") or action["masked"]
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
            if len(hits) < 2 and not (situation == "reject_advice" and i == 0):
                continue
            if re.search("你说，我听|这份.*被听见|那就让这|一定会|保证你", reply["content"]):
                continue
            return [{"id": demo.id, "scene": "同类语气示范", "turns": [cue, reply]}]
    return []
