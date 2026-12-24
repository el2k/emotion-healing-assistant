# -*- coding: utf-8 -*-
"""原创角色情境示范检索；不访问真实聊天记录，不写用户记忆。"""
from __future__ import annotations

import json
from pathlib import Path

from .. import personas
from ..config import settings

_DATA_FILE = Path(__file__).with_name("persona_demos.json")


def _load() -> list[dict]:
    rows = json.loads(_DATA_FILE.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("persona_demos.json 必须是数组")
    return rows


_DEMOS = _load()


def list_demos(persona_id: str | None = None) -> list[dict]:
    return [dict(row) for row in _DEMOS if persona_id is None or row["persona_id"] == persona_id]


def _semantic_tags(query_text: str) -> set[str]:
    tags = set()
    if any(word in query_text for word in ("不需要建议", "不用建议", "别给建议", "不要建议", "别支招")):
        tags.add("拒绝建议")
    if any(word in query_text for word in ("别问", "不要问", "别反问", "让我说完")):
        tags.add("别问")
    if any(word in query_text for word in ("说错", "更正", "纠正", "不是")):
        tags.add("纠正")
    if any(word in query_text for word in ("讲个笑话", "冷笑话", "轻松", "玩笑")):
        tags.update({"玩笑", "笑话", "轻松"})
    return tags


def retrieve(persona_id: str, behavior: str, query_text: str, policy: dict,
             limit: int = 1) -> list[dict]:
    """按角色、行为和场景取最多 1~2 组；与本轮权限冲突的示范直接跳过。"""
    if not (settings.PERSONA_DEMO_ENABLED
            and settings.persona_enabled(persona_id, settings.PERSONA_DEMO_PERSONAS)):
        return []
    if behavior in ("crisis", "image") or not policy:
        return []
    query_text = query_text or ""
    inferred = _semantic_tags(query_text)
    candidates = []
    if (policy.get("card", {}).get("version") == 2 and behavior in ("listen", "chat")
            and policy["card"]["move"] not in ("quiet", "space")
            and not any(word in query_text for word in ("记得", "记住", "之前说", "上次说"))):
        # 只在输入有明确字面关联时取例，不用无关故事填满上下文。
        from .llm_reply import _policy_violation
        for index, pair in enumerate((personas.get(persona_id) or {}).get("examples", [])):
            cue, reply = (part.strip() for part in pair.split("｜"))
            # 不让第三人称示范干扰第一人称叙述。
            if any(pronoun in cue and pronoun not in query_text for pronoun in ("他", "她")):
                continue
            overlap = {cue[i:i + 4] for i in range(len(cue) - 3)
                       if cue[i:i + 4] in query_text}
            if not overlap or _policy_violation(reply, policy):
                continue
            key = f"card-{persona_id}-{index}"
            candidates.append((len(overlap), key, {
                "id": key, "scene": "同类表达", "persona_id": persona_id,
                "turns": [{"role": "user", "content": cue},
                          {"role": "assistant", "content": reply}],
            }))
    for row in _DEMOS:
        if row["persona_id"] != persona_id or row["behavior"] != behavior:
            continue
        if row.get("allow_advice", False) and not policy.get("allow_advice", False):
            continue
        if row.get("allow_question", False) and not policy.get("allow_question", False):
            continue
        row_tags = set(row.get("tags") or [])
        # A refusal constrains the response. It supplies no evidence for the
        # example's topic (e.g. a work dispute) or a second, different refusal.
        if behavior == "listen" and not any(
                tag in query_text or tag in inferred for tag in row_tags - {"拒绝建议"}):
            continue
        score = 0
        for tag in row_tags:
            if len(tag) >= 2 and tag in query_text:
                score += 5
        score += 4 * len(inferred & row_tags)
        if row.get("scene") and row["scene"] in query_text:
            score += 3
        if score > 0:
            candidates.append((score, row["id"], row))
    candidates.sort(key=lambda item: (-item[0], item[1]))
    return [dict(row) for _score, _id, row in candidates[:max(0, min(limit, 2))]]


def build_prompt(rows: list[dict]) -> str:
    if not rows:
        return ""
    lines = ["【原创角色情境示范（只学习语气与关注点，不照抄回复。人物和事件均为虚构）】"]
    for index, row in enumerate(rows[:2], 1):
        lines.append(f"示范 {index}｜{row['scene']}")
        for turn in row["turns"]:
            speaker = "示范用户" if turn["role"] == "user" else "示范角色"
            lines.append(f"{speaker}：{turn['content']}")
    lines.append("示范不是当前用户经历，不得写入用户记忆，也不得引用其中事实回答当前用户。"
                 "若示范与本轮行为决定或用户明确意愿冲突，忽略示范。")
    return "\n".join(lines)
