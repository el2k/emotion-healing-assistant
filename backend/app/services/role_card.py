"""Versioned, local dialogue cards. State belongs to a committed assistant turn."""
import json
import logging
import random
import re
from functools import lru_cache
from pathlib import Path

from ..config import settings
from .dialog_policy import PILOT_PERSONAS, _without_quotes

log = logging.getLogger(__name__)
_DIR = Path(__file__).with_name("role_cards")
_MOVES = {
    "notice": "从本轮一句具体的话接起，点出最牵动对方的细节。",
    "side": "像朋友一样接一句对这件事的直观感受，不猜测其他人的动机。",
    "reflect": "轻声复述对方刚补充的感受，不替对方下结论。",
    "connect": "将新细节与同一话题前文联系起来，只回应新出现的变化。",
    "space": "少说一句，给对方留白。不催着继续讲。",
    "quiet": "只用一句简短确认，随后留白。",
    "repair": "具体改正刚才弄错的地方，不承诺永久记住。",
    "celebrate": "庆祝用户明确说出的进展，不补写未提过的困难和努力。",
    "close": "一句自然告别，不承诺保存谈话。",
    "goodnight": "只说一句晚安，不添加问题或承诺。",
    "chat": "自然回应问候，不臆测时段或对方心情。",
    "answer": "直接给所需内容，保持当前角色的措辞，省去惯用的开场白。",
}
_QUIET = re.compile(r"(?:只想|想|让我|需要|先|就|陪我)(?:自己|一个人)?(?:静一静|安静|静静|待一会|待着)|别说话|不用说话|不用回我")
_HELLO = re.compile(r"(?:你好|嗨|哈[喽啰]|早安?|晚上好|下午好|在吗|hi|hello)[呀啊哦嘛吗!！~～。？? ]*", re.I)
_RECALL = re.compile("记得|记住|之前说|上次说|接下来要")
_SPLIT = re.compile(r"[！!。~～，,、\s…]+")


def _lines(group):
    return (isinstance(group, list) and len(group) >= 2
            and all(isinstance(x, str) and 1 <= len(x.strip()) <= 60 for x in group)
            and len(group) == len(set(group)))


@lru_cache(maxsize=2)
def _load(pid):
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
        groups.extend(r[s] for s in ("repair", "celebrate", "close", "chat"))
        if not all(_lines(g) for g in groups):
            raise ValueError("invalid response bank")
        return data
    except (OSError, KeyError, ValueError, TypeError):
        log.warning("角色卡 %s 无法读取，保留基础行为策略", pid)
        return None


def plan(pid, text, previous, decision, state):
    """Specialize an existing decision, never relax its permissions or tools."""
    behavior = decision["behavior"]
    if (not settings.ROLE_CARDS_ENABLED or pid not in PILOT_PERSONAS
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
    if _RECALL.search(message):
        pass  # keep event evidence and the original missing-memory response
    elif behavior == "listen":
        if _QUIET.search(message) and not re.search("不想静|不想安静|别让我静", message):
            bank = move = "quiet"
            decision["motion"] = "still"
        else:
            seq = data["listen_sequence"]
            count = prior.get("listen_turn", 0)
            if (prior.get("last_behavior") == "listen" and prior.get("topic") == state["topic"]
                    and type(count) is int and 0 < count < 10000):
                turn = count
            bank = "continued" if turn else "first"
            move = seq[0] if not turn else seq[1 + (turn - 1) % (len(seq) - 1)]
            turn += 1
            if move == "space":
                decision["motion"] = "still"
    elif behavior in ("close", "celebrate", "repair"):
        move = behavior
        if behavior == "close" and "晚安" in message:
            move = "goodnight"
        if behavior != "repair" or not state.get("correction"):
            bank = behavior
    elif behavior == "chat" and _HELLO.fullmatch(message):
        bank = move = "chat"
    decision["card"] = {"id": pid, "version": data["version"], "move": move, "bank": bank}
    state["listen_turn"] = turn
    decision["next_state"] = state


def select_demo(rows, card, previous, state):
    """At most one relevant example. Do not inject the same story on consecutive turns."""
    last = (previous or {}).get("last_demo")
    selected = [] if card["move"] == "quiet" else [
        row for row in rows if row["id"] != last][:1]
    state["last_demo"] = selected[0]["id"] if selected else None
    return selected


def direction(card, recent):
    data = _load(card["id"])
    seen = "\n".join(recent[-data["cooldown_turns"]:])
    used = [s for s in data["signature_phrases"] if s in seen]
    return _MOVES[card["move"]] + (" 本轮略去已出现的口头禅：" + "、".join(used) if used else "")


def fallback(card, recent, violates):
    """Only generic social moves use the bank. Help, recall and factual corrections bypass it."""
    if not card or not card["bank"]:
        return None
    if card["move"] == "goodnight":
        return "晚安啦，做个好梦。" if card["id"] == "yui" else "嗯，晚安。"
    data = _load(card["id"])
    key = card["bank"]
    bank = data["responses"]
    if key in ("first", "continued", "quiet"):
        bank = bank["listen"]
    valid = [line for line in bank[key] if not violates(line)]
    pool = [line for line in valid if line not in recent[-data["cooldown_turns"]:]]
    return random.choice(pool or valid) if valid else None


def edit_repetition(text, card, recent):
    """Remove only a repeated standalone greeting. Never cut content out of a sentence."""
    if not card or not recent or not card["bank"]:
        return text
    data = _load(card["id"])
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
