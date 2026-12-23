# -*- coding: utf-8 -*-
"""任务A 校验器：在内存中把六张候选替换进原 30 张集合，调用现有校验器核对全库。

只读原目录 backend/prompts/personas_v3_drafts，绝不写回。
运行（仓库根目录）：
    backend\\.venv\\Scripts\\python.exe -X utf8 docs\\teleagent-round4\\A\\validate.py

检查项：
1. 每张候选通过 validate_personality（结构/字段/情境覆盖/轮次交替/疗愈边界/12356）。
2. 候选保留原身份、边界、护栏、示范ID、情境与行为标注。
3. 替换后全库通过 validate_all（ID 全覆盖、跨角色台词/认知签名不重复、示范总量>=180）。
4. 打印六人 choose_move 基础分排序，供对照表复核。
5. 附带打印剩余 24 张的认知签名与领先动作，供相似风险研判（仅建议，不改文件）。
"""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.personality_engine import (  # noqa: E402
    load_all, validate_all, validate_personality,
)
from app.services.personality_engine.schema import BEHAVIOR_KEYS, TRAIT_KEYS  # noqa: E402

CANDIDATES = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]


def base_scores(card):
    b, t = card.behavior_preferences, card.traits
    return {
        "notice": b.notice + .08 * t.conscientiousness,
        "reflect": b.reflect + .08 * t.emotional_sensitivity,
        "side": b.express_opinion + .16 * t.extraversion,
        "space": b.give_space - .23 + .08 * t.restraint,
        "connect": b.share_perspective + .08 * t.openness,
    }


def ordering(scores):
    return " > ".join(f"{k}{scores[k]:.2f}" for k in sorted(scores, key=scores.get, reverse=True))


def main():
    original = load_all()                      # 只读原 30 张
    expected_ids = set(original)
    merged = dict(original)                    # 内存副本，替换六张
    problems = []

    print("== 单卡校验与保留性核对 ==")
    for pid in CANDIDATES:
        raw = json.loads((HERE / "cards" / f"{pid}.json").read_text(encoding="utf-8-sig"))
        card = validate_personality(raw, source=f"A/cards/{pid}.json")
        o = original[pid]
        checks = {
            "identity": card.identity == o.identity,
            "boundaries": card.relationship.boundaries == o.relationship.boundaries,
            "guardrails": card.guardrails == o.guardrails,
            "example_ids": [e.id for e in card.dialogue_examples] == [e.id for e in o.dialogue_examples],
            "situations": [e.situation for e in card.dialogue_examples] == [e.situation for e in o.dialogue_examples],
            "behaviors": [e.behavior for e in card.dialogue_examples] == [e.behavior for e in o.dialogue_examples],
            "persona_id": card.identity.persona_id == pid,
        }
        bad = [k for k, v in checks.items() if not v]
        if bad:
            problems.append(f"{pid} 保留性核对失败：{bad}")
        merged[pid] = card
        print(f"  {pid}: validate_personality OK；保留性 {'OK' if not bad else bad}")
        print(f"    choose_move 基础分：{ordering(base_scores(card))}")

    print("\n== 全库交叉校验（替换后 30 张）==")
    rep = validate_all(merged, expected_ids=expected_ids)
    print(f"  ok={rep.ok} count={rep.count} examples_total={rep.examples_total}")
    for e in rep.errors:
        print("  ERROR:", e)
    for w in rep.warnings:
        print("  WARN :", w)
    if not rep.ok:
        problems.extend(rep.errors)

    print("\n== 剩余 24 张相似风险参考（仅建议）==")
    for pid, c in sorted(merged.items()):
        if pid in CANDIDATES:
            continue
        lead = max(base_scores(c), key=base_scores(c).get)
        print(f"  {pid:10s} [{c.cognition.entry_point:7s}/{lead:7s}] {c.cognition.first_attention}")

    result = {
        "ok": not problems,
        "count": rep.count,
        "examples_total": rep.examples_total,
        "errors": rep.errors,
        "warnings": rep.warnings,
        "preservation_problems": problems,
        "candidate_scores": {pid: base_scores(merged[pid]) for pid in CANDIDATES},
    }
    (HERE / "validation_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n结果已写入", HERE / "validation_result.json")
    print("总结:", "PASS" if not problems else "FAIL")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())