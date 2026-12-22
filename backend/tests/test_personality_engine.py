# -*- coding: utf-8 -*-
"""P0-C 第三代人格引擎完整性测试。

覆盖：30 角色全覆盖、Schema 结构、数值范围与区分度、六类情境与轮次交替、
疗愈角色专业边界、跨角色反同质化闸门、加载器接口与非法数据拒绝。
独立运行，不接入聊天流程，不触碰数据库与真实模型。
"""
import json

import pytest
from pydantic import ValidationError

from app.services.personality_engine import (
    BEHAVIOR_KEYS,
    SITUATIONS,
    TRAIT_KEYS,
    PersonalityCard,
    clear_cache,
    list_personalities,
    load_all,
    load_personality,
    validate_all,
    validate_personality,
)

EXPECTED_IDS = {
    "nuan", "mama", "sister", "xiaomei", "anime", "succubus", "yui",
    "heal_dep", "heal_anx", "heal_ocd", "heal_ptsd", "heal_soc", "heal_eat", "heal_bip",
    "hinata", "naruto", "sakura", "kakashi", "nezuko",
    "paimon", "ganyu", "hutao", "raiden", "nahida", "furina", "zhongli", "venti", "klee",
    "march7", "danheng",
}
HEAL_IDS = {"heal_dep", "heal_anx", "heal_ocd", "heal_ptsd", "heal_soc", "heal_eat", "heal_bip"}


@pytest.fixture(scope="module")
def cards():
    clear_cache()
    return load_all()


def _valid_dict() -> dict:
    return load_personality("nuan").model_dump(mode="json")


# ---------------------------------------------------------------- 全库覆盖
def test_thirty_cards_all_ids(cards):
    assert set(cards) == EXPECTED_IDS
    assert len(cards) == 30


def test_list_personalities_summary(cards):
    rows = list_personalities()
    assert len(rows) == 30
    assert {r["persona_id"] for r in rows} == EXPECTED_IDS
    for r in rows:
        assert r["name"] and r["category"] and r["positioning"]
        assert r["entry_point"] in ("fact", "feeling", "mixed")
        assert r["example_count"] >= 6


def test_load_personality_each():
    for pid in EXPECTED_IDS:
        c = load_personality(pid)
        assert isinstance(c, PersonalityCard)
        assert c.identity.persona_id == pid


def test_load_unknown_raises():
    with pytest.raises(KeyError):
        load_personality("no_such_persona")


def test_filename_matches_id(cards):
    from app.services.personality_engine import drafts_dir
    for pid in EXPECTED_IDS:
        assert (drafts_dir() / f"{pid}.json").is_file()


# ---------------------------------------------------------------- 示范结构
def test_example_coverage_and_rounds(cards):
    total = 0
    for pid, c in cards.items():
        assert len(c.dialogue_examples) >= 6, pid
        covered = {e.situation for e in c.dialogue_examples}
        assert covered == set(SITUATIONS), f"{pid} 缺情境 {set(SITUATIONS) - covered}"
        for e in c.dialogue_examples:
            assert len(e.turns) >= 4 and len(e.turns) % 2 == 0, e.id
            for i, t in enumerate(e.turns):
                assert t.role == ("user" if i % 2 == 0 else "assistant"), e.id
            assert e.id.startswith(pid + "-"), e.id
            assert e.intent and e.behavior
        total += len(c.dialogue_examples)
    assert total >= 180


def test_behavior_labels_valid(cards):
    allowed = set(BEHAVIOR_KEYS) | {"close"}
    for c in cards.values():
        for e in c.dialogue_examples:
            assert e.behavior in allowed


# ---------------------------------------------------------------- 数值
def test_traits_range_and_variance(cards):
    for pid, c in cards.items():
        vals = [getattr(c.traits, k) for k in TRAIT_KEYS]
        assert all(0.0 <= v <= 1.0 for v in vals), pid
        assert len(set(vals)) >= 4, pid
        assert c.traits.notes


def test_behavior_range_and_variance(cards):
    for pid, c in cards.items():
        vals = [getattr(c.behavior_preferences, k) for k in BEHAVIOR_KEYS]
        assert all(0.0 <= v <= 1.0 for v in vals), pid
        assert len(set(vals)) >= 4, pid


# ---------------------------------------------------------------- 疗愈边界
def test_heal_guardrails(cards):
    for pid in HEAL_IDS:
        g = cards[pid].guardrails
        assert g.is_healing_role and g.heal_target, pid
        joined = " ".join(g.professional_limits)
        for kw in ("诊断", "药", "保证", "资质"):
            assert kw in joined, f"{pid} 缺 {kw}"
    for pid, c in cards.items():
        assert "12356" in c.guardrails.crisis_note, pid
        assert len(c.guardrails.autonomy_rules) >= 2, pid
        assert c.identity.is_fictional is True, pid
        assert c.world_knowledge.fiction_note, pid


def test_non_heal_not_marked(cards):
    for pid, c in cards.items():
        if pid not in HEAL_IDS:
            assert c.guardrails.is_healing_role is False, pid


# ---------------------------------------------------------------- 反同质化
def test_cross_validation_pass(cards):
    rep = validate_all(cards, expected_ids=EXPECTED_IDS)
    assert rep.ok, rep.errors
    assert rep.count == 30
    assert rep.examples_total >= 180
    assert not rep.errors


def test_no_cross_persona_duplicate_lines(cards):
    seen = {}
    for pid, c in cards.items():
        for e in c.dialogue_examples:
            for t in e.turns:
                if t.role == "assistant":
                    assert t.content not in seen or seen[t.content] == pid, \
                        f"跨角色重复：{seen.get(t.content)} / {pid}：{t.content}"
                    seen[t.content] = pid


def test_cognition_signatures_unique(cards):
    sigs = [c.cognition.first_attention for c in cards.values()]
    assert len(set(sigs)) == len(sigs)


# ---------------------------------------------------------------- 非法拒绝
def test_validate_accepts_valid():
    assert isinstance(validate_personality(_valid_dict()), PersonalityCard)


def test_reject_trait_out_of_range():
    d = _valid_dict()
    d["traits"]["extraversion"] = 1.5
    with pytest.raises(ValidationError):
        validate_personality(d)


def test_reject_missing_section():
    d = _valid_dict()
    del d["cognition"]
    with pytest.raises(ValidationError):
        validate_personality(d)


def test_reject_wrong_turn_order():
    d = _valid_dict()
    d["dialogue_examples"][0]["turns"][0]["role"] = "assistant"
    with pytest.raises(ValidationError):
        validate_personality(d)


def test_reject_missing_situation():
    d = _valid_dict()
    d["dialogue_examples"] = [e for e in d["dialogue_examples"] if e["situation"] != "correction"]
    with pytest.raises(ValidationError):
        validate_personality(d)


def test_reject_flat_behavior():
    d = _valid_dict()
    for k in BEHAVIOR_KEYS:
        d["behavior_preferences"][k] = 0.5
    with pytest.raises(ValidationError):
        validate_personality(d)


def test_reject_heal_without_limits():
    d = load_personality("heal_dep").model_dump(mode="json")
    d["guardrails"]["professional_limits"] = []
    with pytest.raises(ValidationError):
        validate_personality(d)


def test_reject_crisis_without_hotline():
    d = _valid_dict()
    d["guardrails"]["crisis_note"] = "出现危险时引导专业求助。"
    with pytest.raises(ValidationError):
        validate_personality(d)


def test_reject_example_id_prefix():
    d = _valid_dict()
    d["dialogue_examples"][0]["id"] = "wrong-prefix-1"
    with pytest.raises(ValidationError):
        validate_personality(d)


def test_reject_extra_field():
    d = _valid_dict()
    d["identity"]["unexpected"] = "x"
    with pytest.raises(ValidationError):
        validate_personality(d)


# ---------------------------------------------------------------- 加载器隔离
def test_dir_override(tmp_path, monkeypatch):
    src = load_personality("nuan").model_dump(mode="json")
    (tmp_path / "nuan.json").write_text(json.dumps(src, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("PERSONALITY_V3_DIR", str(tmp_path))
    clear_cache()
    try:
        got = load_all()
        assert set(got) == {"nuan"}
        assert load_personality("nuan").identity.name == "小窝"
    finally:
        monkeypatch.delenv("PERSONALITY_V3_DIR", raising=False)
        clear_cache()