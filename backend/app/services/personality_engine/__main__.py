# -*- coding: utf-8 -*-
"""独立自检入口：python -m app.services.personality_engine

加载全部 v3 草稿并执行结构 + 交叉校验，打印报告。不触碰运行时与数据库。
"""
from __future__ import annotations

import sys

from .loader import load_all
from .validator import validate_all

EXPECTED_IDS = {
    "nuan", "mama", "sister", "xiaomei", "anime", "succubus", "yui",
    "heal_dep", "heal_anx", "heal_ocd", "heal_ptsd", "heal_soc", "heal_eat", "heal_bip",
    "hinata", "naruto", "sakura", "kakashi", "nezuko",
    "paimon", "ganyu", "hutao", "raiden", "nahida", "furina", "zhongli", "venti", "klee",
    "march7", "danheng",
}


def main() -> int:
    try:
        cards = load_all()
    except Exception as e:
        print(f"[FAIL] 加载失败：{e}")
        return 1
    rep = validate_all(cards, expected_ids=EXPECTED_IDS)
    print(f"角色数：{rep.count}  示范总组数：{rep.examples_total}")
    for w in rep.warnings:
        print(f"[WARN] {w}")
    for e in rep.errors:
        print(f"[ERROR] {e}")
    print("RESULT:", "PASS" if rep.ok else "FAIL")
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())