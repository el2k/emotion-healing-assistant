"""Replay the original synthetic rule cases without changing TeleAgent's baseline."""
import json
from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE / "C"))
import run_baseline as baseline  # sets backend path and offline environment
from app import personas
from app.services import dialogue_engine
from app.services.personality_engine import load_all, validate_all


def main():
    source = HERE / "C/cases.json"
    spec = json.loads(source.read_text(encoding="utf8"))
    before = json.loads((HERE / "pre-integration.json").read_text(encoding="utf8"))
    old = {(row["pid"], row["case_id"], row["turn"]): row for row in before["observed"]}
    old_errors, common_errors = 0, 0
    report = validate_all(load_all(), expected_ids={p["id"] for p in personas.PERSONAS})
    if not report.ok:
        raise ValueError(report.errors)
    changed, deviations, total = Counter(), [], 0
    for pid in spec["personas"]:
        for case in spec["cases"]:
            texts = [t["text"] for t in case["turns"]]
            rows = dialogue_engine.preview(pid, personas.get(pid)["rhythm"], texts)["results"]
            for turn, result in zip(case["turns"], rows, strict=True):
                total += 1
                ref = old[(pid, case["id"], turn["turn"])]
                if ref["text"] != turn["text"]:
                    raise ValueError("Scenario text changed. Capture a paired baseline again.")
                prev = ref["result"].copy()
                prev["context"] = "" if prev["empty_context"] else " / ".join(["…", *prev["context_markers"]])
                shared = {k: v for k, v in turn["expected"].items() if k not in ("distance", "stage", "kb")}
                old_errors += bool(baseline.compare(shared, prev))
                common_errors += bool(baseline.compare(shared, result))
                mismatch = baseline.compare(turn["expected"], result)
                if mismatch:
                    deviations.append([pid, case["id"], turn["turn"], mismatch])
                changed[result["move"]] += 1
    summary = dict(cards=report.count, examples=report.examples_total, decisions=total,
                   previous_shared_deviations=old_errors, current_shared_deviations=common_errors,
                   current_deviations=len(deviations), moves=changed,
                   result_kind="offline_rule_replay", human_review="pending")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if deviations:
        print(json.dumps(deviations, ensure_ascii=False, indent=2))
    return int(bool(deviations) or total != 144)


if __name__ == "__main__":
    raise SystemExit(main())
