# -*- coding: utf-8 -*-
"""v3 人格卡加载器：从 backend/prompts/personas_v3_drafts/ 读取独立 JSON。

独立运行，不接入正式聊天流程。目录可用环境变量 PERSONALITY_V3_DIR 覆盖
（供测试与离线评测使用）。带简单缓存，文件修改后可调用 clear_cache()。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .schema import PersonalityCard
from .validator import validate_personality

_DEFAULT_DIR = Path(__file__).resolve().parents[3] / "prompts" / "personas_v3_drafts"
_CACHE: dict[str, PersonalityCard] = {}


def drafts_dir() -> Path:
    """当前草稿目录（每次读取环境变量，便于测试切换）。"""
    override = os.environ.get("PERSONALITY_V3_DIR")
    return Path(override) if override else _DEFAULT_DIR


def clear_cache() -> None:
    _CACHE.clear()


def _read_raw(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise ValueError(f"{path.name} 不是合法 JSON：{e}") from e


def load_personality(persona_id: str) -> PersonalityCard:
    """按角色 ID 加载并校验一张 v3 人格卡。不存在时抛 KeyError。"""
    if not re.fullmatch(r"[a-z0-9_]{1,32}", persona_id):
        raise KeyError("无效角色编号")
    if persona_id in _CACHE:
        return _CACHE[persona_id]
    path = drafts_dir() / f"{persona_id}.json"
    if not path.is_file():
        raise KeyError(f"未找到角色 {persona_id} 的 v3 人格卡：{path}")
    data = _read_raw(path)
    card = validate_personality(data, source=path.name)
    if card.identity.persona_id != persona_id:
        raise ValueError(
            f"{path.name} 内 persona_id={card.identity.persona_id} 与文件名 {persona_id} 不一致")
    _CACHE[persona_id] = card
    return card


def load_all() -> dict[str, PersonalityCard]:
    """加载目录下全部人格卡，按 persona_id 索引。任一文件非法即抛错。"""
    out: dict[str, PersonalityCard] = {}
    for path in sorted(drafts_dir().glob("*.json")):
        data = _read_raw(path)
        card = validate_personality(data, source=path.name)
        pid = card.identity.persona_id
        if pid in out:
            raise ValueError(f"persona_id 重复：{pid}（{path.name}）")
        if path.stem != pid:
            raise ValueError(f"{path.name} 文件名与 persona_id={pid} 不一致")
        out[pid] = card
    return out


def list_personalities() -> list[dict]:
    """列出全部人格卡摘要（供程序浏览，不含完整示范正文）。"""
    cards = load_all()
    return [
        {
            "persona_id": c.identity.persona_id,
            "name": c.identity.name,
            "category": c.identity.category,
            "work": c.identity.work,
            "positioning": c.identity.positioning,
            "entry_point": c.cognition.entry_point,
            "sentence_length": c.communication.sentence_length,
            "is_healing_role": c.guardrails.is_healing_role,
            "heal_target": c.guardrails.heal_target,
            "model_3d": c.identity.model_3d,
            "example_count": len(c.dialogue_examples),
        }
        for c in cards.values()
    ]