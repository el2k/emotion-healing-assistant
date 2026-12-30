"""Check human-authored labels and rank independently of the runtime router."""
import json
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDS = "nuan yui mama sister hinata zhongli".split()
KEYS = set("effort choice preference relief joy concern distress longing memory witness".split())
FIELDS = set("scene persona_id user_text available selected evidence reply reason".split())


def validate(profiles, rows):
    errors = []
    groups = defaultdict(list)
    ranks = {}
    if set(profiles) != set(IDS):
        errors.append("role set")
    for pid, items in profiles.items():
        keys = [x.get("cue") for x in items]
        if len(set(keys)) != len(keys) or not 5 <= len(keys) <= 9 or set(keys) - KEYS:
            errors.append(pid+" invalid rank")
        ranks[pid] = keys
        for x in items:
            if set(x) != {"cue", "instruction"} or not 12 <= len(x["instruction"].strip()) <= 48:
                errors.append(pid+" invalid instruction")
    for n, row in enumerate(rows, 1):
        if set(row) != FIELDS or not all(row.get(k) for k in ("scene","user_text","reply","reason")):
            errors.append(f"{n} fields")
            continue
        groups[row["scene"]].append(row)
        available = row["available"]
        if len(available) != len(set(available)) or set(available) - KEYS:
            errors.append(f"{n} keys")
        pick = next((k for k in ranks.get(row["persona_id"], []) if k in available), None)
        ev = row["evidence"]
        if row["selected"] != pick or (not pick and ev != "") or (
                pick and (not ev.strip() or ev not in row["user_text"])):
            errors.append(f"{n} choice/evidence")
    sizes = []
    for scene, group in groups.items():
        sizes.append(len(group[0]["available"]))
        if (sorted(r["persona_id"] for r in group) != sorted(IDS) or
                len({(r["user_text"], frozenset(r["available"])) for r in group}) != 1):
            errors.append(scene+" coverage")
    if len(rows) != 36 or len(sizes) != 6 or sizes.count(0) != 1 or sizes.count(1) != 1:
        errors.append("scene mix")
    return errors


if __name__ == "__main__":
    profiles = json.loads((HERE/"attention.json").read_text("utf8"))
    rows = [json.loads(s) for s in (HERE/"cases.jsonl").read_text("utf8").splitlines()]
    errors = validate(profiles, rows)
    print("rows", len(rows), "errors", len(errors), errors)
    print("Risk: design labels precede scene filters. See README for separate pipeline replay.")
    raise SystemExit(bool(errors))
