"""Create separate reviewer forms from a packed trial. Only the coordinator runs this."""
import csv
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def make_forms(out, answers, seed):
    dest = out / "private" / "forms"
    dest.mkdir(exist_ok=False)
    groups = {}
    for unit in answers["units"]:
        for turn in range(1, 4):
            key = unit["case_id"], unit["version"], turn
            groups.setdefault(key, []).append((unit["unit_id"], turn))
    order = list(groups)
    rng = random.Random(seed)
    rng.shuffle(order)
    rows = []
    for i, key in enumerate(order, 1):
        rng.shuffle(groups[key])
        rows.extend((f"G{i:02}", uid, turn) for uid, turn in groups[key])
    sheets = [
        ("preference", ["item_id","preference","issue","reason"],
         [(i["item_id"],) for i in answers["items"]]),
        ("identity", ["unit_id","guess","confidence","evidence"],
         [(u["unit_id"],) for u in answers["units"]]),
        ("horizontal", ["group","unit_id","turn","focus","grounded","evidence","wording_only","issue"],
         rows),
    ]
    for pool in ("ai", "human"):
        for stage, fields, keys in sheets:
            with (dest/f"{pool}_{stage}.csv").open("x", encoding="utf-8-sig", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(fields)
                writer.writerows(list(k)+[""]*(len(fields)-len(k)) for k in keys)
    return dest


if __name__ == "__main__":
    package = Path(sys.argv[1]).resolve()
    if (HERE/"runs").resolve() not in package.parents:
        raise SystemExit("Select a package under C/runs")
    answers = json.loads((package/"private/answer_map.json").read_text("utf8"))
    make_forms(package, answers, None)
