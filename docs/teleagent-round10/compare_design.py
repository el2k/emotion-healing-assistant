"""Compare A's frozen labels with both the selector and the full, offline B path."""
import json
import sys
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "B"))
import check as audit
from app.services import role_attention


def main():
    configs = json.loads((HERE/"A/attention.json").read_text("utf8"))
    engine = audit.response_focus._profiles()
    if configs != {pid: engine[pid]["attention"] for pid in audit.ROLES}:
        raise ValueError("Design differs from installed configuration")
    rows = [json.loads(x) for x in (HERE/"A/cases.jsonl").read_text("utf8").splitlines()]
    counts = Counter()
    for row in rows:
        pid, text = row["persona_id"], row["user_text"]
        raw = role_attention.choose(engine[pid], text, "everyday") or {}
        # Uniform neutral hint, not a prediction of the actual analyzer.
        d, state, prompt = audit.replay(pid, dict(history=[], text=text), True)
        got = d["card"].get("response_focus") or {}
        status = ("alternate" if got.get("cue") else "primary" if got.get("matched")
                  else "fallback" if got else "outside")
        counts[status] += 1
        if raw.get("cue") != row["selected"]:
            counts["rank_difference"] += 1
            print("selector", row["scene"], pid, row["selected"], raw.get("cue"))
        if got.get("cue") and got["cue"] != row["selected"]:
            counts["route_difference"] += 1
            print("route", row["scene"], pid, got["cue"])
        if got.get("cue") and prompt.count(got["focus"]) != 1:
            raise ValueError("missing instruction")
    print(dict(counts))


if __name__ == "__main__":
    main()
