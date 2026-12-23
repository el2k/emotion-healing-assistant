"""Read-only rule preview for round 5. No reply generation or model calls."""
import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.dont_write_bytecode = True
os.environ.update(LLM_ENABLED="false", DEBUG="true", DATABASE_URL="",
                  DIALOG_POLICY_ENABLED="true", DIALOG_POLICY_PERSONAS="*",
                  ROLE_CARDS_ENABLED="true", DIALOGUE_ENGINE_V3="true")
from app import personas
from app.services import dialogue_engine
from app.services.personality_engine import load_all, validate_all

PILOT = "nuan yui mama sister hinata zhongli".split()
OTHER = "anime danheng furina ganyu hutao kakashi klee march7 nahida naruto nezuko paimon raiden sakura succubus venti xiaomei".split()


def main():
    cases = json.loads((HERE / "dev-cases.json").read_text(encoding="utf8"))
    cards = load_all()
    check = validate_all(cards, {p["id"] for p in personas.PERSONAS})
    assert check.ok and len(cards) == 30, check.errors
    assert len(set(PILOT + OTHER)) == 23
    assert set(PILOT + OTHER) == {k for k in cards if not k.startswith("heal_")}
    rows = {}
    for pid in PILOT + OTHER:
        rows[pid] = {}
        for case in cases:
            results = dialogue_engine.preview(pid, personas.get(pid)["rhythm"], case["turns"])["results"]
            rows[pid][case["id"]] = [{k: r[k] for k in ("behavior", "move", "subject", "advice",
                                         "question", "stage", "context")} for r in results]
    counts = {c["id"]: [dict(Counter(rows[p][c["id"]][i]["move"] for p in rows))
                         for i in range(len(c["turns"]))] for c in cases}
    print(json.dumps({"type": "development_rule_preview_only", "moves": counts, "rows": rows},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
