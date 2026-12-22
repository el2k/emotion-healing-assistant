# -*- coding: utf-8 -*-
"""v3 人格卡校验器：单卡结构校验 + 全库交叉校验（反同质化闸门）。

单卡校验由 Pydantic Schema 完成（字段、范围、情境覆盖、轮次交替、疗愈边界）。
交叉校验额外检查：
- 不同角色的 assistant 示范台词不得逐字相同（防批量换名）；
- 不同角色的认知签名（first_attention）不得逐字相同；
- 每个角色的 traits / behavior_preferences 必须有足够区分度；
- 30 个既有角色 ID 全覆盖（可选，传入 expected_ids 时启用）。
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from pydantic import ValidationError

from .schema import BEHAVIOR_KEYS, TRAIT_KEYS, PersonalityCard


def validate_personality(data: dict, source: str = "<memory>") -> PersonalityCard:
    """校验一份人格数据，返回 PersonalityCard；非法时抛 pydantic.ValidationError。

    source 仅用于错误上下文说明，不改变异常类型，便于调用方统一捕获。
    """
    try:
        return PersonalityCard.model_validate(data)
    except ValidationError as e:
        e.add_note(f"来源：{source}")
        raise


@dataclass
class ValidationReport:
    ok: bool = True
    count: int = 0
    examples_total: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "count": self.count,
            "examples_total": self.examples_total,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def validate_all(cards: dict[str, PersonalityCard],
                 expected_ids: set[str] | None = None) -> ValidationReport:
    """对已加载的全库做交叉校验。cards 为 {persona_id: PersonalityCard}。"""
    rep = ValidationReport(count=len(cards))
    rep.examples_total = sum(len(c.dialogue_examples) for c in cards.values())

    if expected_ids is not None:
        missing = expected_ids - set(cards)
        extra = set(cards) - expected_ids
        if missing:
            rep.errors.append(f"缺少角色：{sorted(missing)}")
        if extra:
            rep.errors.append(f"出现未登记角色：{sorted(extra)}")

    # 1) 跨角色 assistant 台词逐字重复
    line_owners: dict[str, set[str]] = defaultdict(set)
    for pid, c in cards.items():
        for ex in c.dialogue_examples:
            for t in ex.turns:
                if t.role == "assistant":
                    line_owners[t.content].add(pid)
    for line, owners in line_owners.items():
        if len(owners) > 1:
            rep.errors.append(
                f"跨角色重复台词（{sorted(owners)}）：{line[:40]}…")

    # 2) 认知签名逐字重复
    sig_owners: dict[str, set[str]] = defaultdict(set)
    for pid, c in cards.items():
        sig_owners[c.cognition.first_attention].add(pid)
    for sig, owners in sig_owners.items():
        if len(owners) > 1:
            rep.errors.append(f"认知签名重复（{sorted(owners)}）：{sig[:40]}…")

    # 3) 区分度：traits 与 behavior 的取值离散度
    for pid, c in cards.items():
        tvals = [getattr(c.traits, k) for k in TRAIT_KEYS]
        bvals = [getattr(c.behavior_preferences, k) for k in BEHAVIOR_KEYS]
        if len(set(tvals)) < 5:
            rep.warnings.append(f"{pid} traits 区分度偏低（不同取值 {len(set(tvals))} 个）")
        if len(set(bvals)) < 5:
            rep.warnings.append(f"{pid} behavior_preferences 区分度偏低（不同取值 {len(set(bvals))} 个）")

    # 4) 示范总量底线
    if rep.examples_total < 180:
        rep.errors.append(f"示范总量 {rep.examples_total} 少于 180 组")
    for pid, c in cards.items():
        if len(c.dialogue_examples) < 6:
            rep.errors.append(f"{pid} 示范少于 6 组")

    rep.ok = not rep.errors
    return rep