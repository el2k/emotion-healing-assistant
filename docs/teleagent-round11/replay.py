"""Screen visible archived model outputs offline. No calls, re-generation or re-scoring."""
import json
import sys
from collections import Counter
from pathlib import Path

PREVIOUS = Path(__file__).resolve().parents[1] / "teleagent-round10"
RUN = PREVIOUS/"C/runs/eval10q"


def main():
    if not (RUN/"private/ai-horizontal.json").exists():
        raise SystemExit("No R10 archive on this device. Use the public regression tests.")
    # This import installs the R10 audit's network / DB / dotenv isolation.
    sys.path.insert(0, str(PREVIOUS/"B"))
    import check  # noqa: F401
    from app.services import reply_grounding

    def read(name):
        return json.loads((RUN/name).read_text("utf8"))

    mapping = read("package/private/answer_map.json")
    marks = read("private/ai-horizontal.json")
    if not marks.get("locked") or len(marks["rows"]) != 144:
        raise ValueError("Incomplete assessment")
    labels = {(r["unit_id"], int(r["turn"])): r["grounded"] for r in marks["rows"]}
    for version, label in (("r9", "round-nine"), ("r10", "round-ten")):
        units = {(u["persona_id"], u["case_id"]): u["unit_id"] for u in mapping["units"]
                 if u["version"] == label}
        rows = (RUN/f"private/{version}.jsonl").read_text("utf8").splitlines()
        if len(units) != 24 or len(rows) != 72:
            raise ValueError("Incomplete archive")
        hits, marks_by_hit = Counter(), Counter()
        for line in rows:
            r = json.loads(line)
            if r["reply_source"] != "llm":
                continue
            unit = units[r["persona_id"], r["case_id"]]
            issue = reply_grounding.check(r["reply"], r["user_text"])
            hits[reply_grounding.REASONS.get(issue, "no_match")] += 1
            marks_by_hit[labels[unit, r["turn"]], bool(issue)] += 1
        print(version, "visible model replies", sum(hits.values()), dict(hits))
        print("screen only / prior AI labels", dict(marks_by_hit))


if __name__ == "__main__":
    main()
