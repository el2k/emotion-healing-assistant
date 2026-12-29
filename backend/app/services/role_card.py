"""Versioned, local dialogue cards. State belongs to a committed assistant turn."""
import json
import logging
import random
import re
from functools import lru_cache
from pathlib import Path

from .. import personas
from ..config import settings
from .dialog_policy import PILOT_PERSONAS, _without_quotes

log = logging.getLogger(__name__)
_DIR = Path(__file__).with_name("role_cards")
_MOVES = {
    "notice": "从明确说过的事里挑一处你最在意的，说出你的反应。",
    "side": "只给一句你自己听完后的第一反应，用第一人称说你对这件事的感受，不转述用户心情，不补分析。",
    "reflect": "只回应对方已说出的感受，轻声点出让人为难的地方，给对方留些余地。",
    "connect": "前文只作背景。说说听完这句后你改变看法的那一点，不做前后对照总结。",
    "space": "少说一句，给对方留白。不催着继续讲。",
    "quiet": "只用一句简短确认，随后留白。",
    "repair": "具体改正刚才弄错的地方，不承诺永久记住。",
    "celebrate": "庆祝用户明确说出的进展，不补写未提过的困难和努力。",
    "close": "一句自然告别，不承诺保存谈话。",
    "goodnight": "只说一句晚安，不添加问题或承诺。",
    "chat": "自然回应问候，不臆测时段或对方心情。",
    "answer": "直接给所需内容，保持当前角色的措辞，省去惯用的开场白。",
}
_QUIET = re.compile(r"(?:只想|想|让我|需要|先|就|陪我)(?:自己|一个人)?(?:静一静|安静|静静|待一会|待着)|别说话|不用说话|不用回我|(?:^|[，。！,!\s]|我)(?:现在|今天|有点)?(?:不太想|不想|不愿意)说话")
_HELLO = re.compile(r"(?:你好|嗨|哈[喽啰]|早安?|晚上好|下午好|在吗|hi|hello)[呀啊哦嘛吗!！~～。？? ]*", re.I)
_RECALL = re.compile("记得|记住|之前说|上次说|接下来要")
_SPLIT = re.compile(r"[！!。~～，,、\s…]+")


def _lines(group):
    return (isinstance(group, list) and len(group) >= 2
            and all(isinstance(x, str) and 1 <= len(x.strip()) <= 60 for x in group)
            and len(group) == len(set(group)))


@lru_cache(maxsize=2)
def _legacy(pid):
    try:
        data = json.loads((_DIR / f"{pid}.json").read_text(encoding="utf-8-sig"))
        if (data["id"] != pid or data["version"] != 1
                or type(data["cooldown_turns"]) is not int or not 1 <= data["cooldown_turns"] <= 3
                or not _lines(data["signature_phrases"])
                or not _lines(data["listen_sequence"])
                or not set(data["listen_sequence"]) <= {"notice", "side", "reflect", "connect", "space"}):
            raise ValueError("unsupported card settings")
        r = data["responses"]
        groups = [r["listen"][s] for s in ("first", "continued", "quiet")]
        groups.extend(r[s] for s in ("repair", "celebrate", "close", "goodnight", "chat"))
        if not all(_lines(g) for g in groups):
            raise ValueError("invalid response bank")
        return data
    except (OSError, KeyError, ValueError, TypeError):
        log.warning("角色卡 %s 无法读取，保留基础行为策略", pid)
        return None


_SHARED = {
    "repair": ["抱歉，刚才我听岔了。", "嗯，我收回刚才那句。"],
    "close": ["好，回头见。", "那就先聊到这儿。"],
    "goodnight": ["晚安，好梦。", "嗯，晚安。"],
    "listen": {"quiet": ["好，我不打扰。", "嗯，安静一会儿。"]},
}


def _load(pid):
    # 仅缓存旧版补充语料。可编辑部分每轮从同一张热加载的卡读取。
    p = personas.get(pid) if pid else None
    legacy = _legacy(pid) if pid in PILOT_PERSONAS else None
    if not p or not p.get("rhythm"):
        return legacy
    voice = p["voice"]
    extra = legacy["responses"] if legacy else _SHARED
    return {
        "id": pid, "version": 2, "cooldown_turns": 3,
        "signature_phrases": p["catchphrases"], "listen_sequence": p["rhythm"],
        "responses": {
            **extra, "listen": {**extra["listen"], "first": voice["neg"],
                                "continued": extra["listen"].get("continued", voice["neg"])},
            "chat": voice["neu"], "celebrate": voice["pos"],
        },
    }


def plan(pid, text, previous, decision, state, *, profile=None, frame=None, rhythm=None):
    """Specialize an existing decision, never relax its permissions or tools."""
    behavior = decision["behavior"]
    if (not settings.ROLE_CARDS_ENABLED
            or behavior in ("crisis", "image")):
        return
    data = _load(pid)
    if not data:
        return
    prior = previous or {}
    message = _without_quotes(text or "").strip()
    turn = 0
    bank = None
    move = "answer"
    if _RECALL.search(message) and not (frame and frame.silence_requested):
        pass  # keep event evidence and the original missing-memory response
    elif behavior == "listen":
        quiet = _QUIET.search(message) and not re.search(
            r"不想静|不想安静|别让我静|(?:不是|并非|并不|没有)(?:真的|要|再)?(?:想|需要|让我)", message)
        if frame and frame.subject.kind.value in ("other", "mixed") and not frame.silence_requested:
            quiet = False
        if quiet or (frame and frame.silence_requested):
            bank = move = "quiet"
            decision["motion"] = "still"
        else:
            seq = rhythm or data["listen_sequence"]
            count = prior.get("listen_turn", 0)
            if (prior.get("last_behavior") == "listen" and prior.get("topic") == state["topic"]
                    and type(count) is int and 0 < count < 10000):
                turn = count
            bank = "continued" if turn else "first"
            if profile and frame:
                from .dialogue_engine import choose_move
                move = choose_move(profile, frame, message, prior, bool(turn), seq)
            else:
                move = seq[0] if not turn else seq[1 + (turn - 1) % (len(seq) - 1)]
            turn += 1
            if move == "space":
                decision["motion"] = "still"
    elif behavior in ("close", "celebrate", "repair"):
        move = behavior
        if behavior == "close" and "晚安" in message:
            move = "goodnight"
        if behavior != "repair" or not state.get("correction"):
            bank = move
    elif behavior == "chat" and _HELLO.fullmatch(message):
        bank = move = "chat"
    decision["card"] = {"id": pid, "version": data["version"], "move": move, "bank": bank}
    state["listen_turn"] = turn
    decision["next_state"] = state


def select_demo(rows, card, previous, state):
    """At most one relevant example. Do not inject the same story on consecutive turns."""
    last = (previous or {}).get("last_demo")
    selected = [] if (card["move"] == "quiet" or card.get("delivery") in
                      ("observation", "weighing", "draft", "self_correction", "restrained")) else [
        row for row in rows if row["id"] != last][:1]
    state["last_demo"] = selected[0]["id"] if selected else None
    return selected


def cooldown(card, recent):
    data = _load(card["id"])
    if not data:
        return ""
    seen = "\n".join(recent[-data["cooldown_turns"]:])
    used = [s for s in data["signature_phrases"] if s in seen]
    return " 本轮略去已出现的口头禅：" + "、".join(used) if used else ""


def direction(card, recent):
    if "self_correction" in card.get("fact_limits", ()):
        return "跟着对方最新的说法接话，略过改口本身。"
    if card.get("one_sentence"):
        return "只输出一句可直接发送的正文，不加引导或解释。除非对方明确要求，保持中性陈述，避免自责和表态。"
    direction_text = _MOVES[card["move"]]
    if card.get("response_focus"):
        direction_text = "按这个角度直接接话，不复述分析过程或规则。"
    return direction_text + cooldown(card, recent)


def fallback(card, recent, violates):
    """Only generic social moves use the bank. Help, recall and factual corrections bypass it."""
    if not card or not card["bank"]:
        return None
    data = _load(card["id"])
    if not data:
        return None
    key = card["bank"]
    bank = data["responses"]
    if key in ("first", "continued", "quiet"):
        bank = bank["listen"]
    valid = [line for line in bank[key] if not violates(line)]
    pool = [line for line in valid if line not in recent[-data["cooldown_turns"]:]]
    if pool:
        return random.choice(pool)
    return next((x for x in valid if x not in recent[-1:]), valid[0] if valid else None)


def edit_repetition(text, card, recent):
    """Remove only a repeated standalone greeting. Never cut content out of a sentence."""
    if not card or not recent or not card["bank"]:
        return text
    data = _load(card["id"])
    if not data:
        return text
    history = recent[-data["cooldown_turns"]:]
    if text.strip() in history:
        return ""
    phrases = data["signature_phrases"]
    head = text
    while head:
        split = _SPLIT.search(head)
        if not split or head[:split.start()] not in phrases:
            break
        if not any(head[:split.start()] in old for old in history):
            break
        head = head[split.end():]
    return head if len(head.strip()) >= 4 else ("" if not head.strip() else text)
