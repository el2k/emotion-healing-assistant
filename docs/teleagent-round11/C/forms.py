"""Create separate reviewer forms from a packed trial. Only the coordinator runs this.

第十一轮改动：同题横向表增列 unsupported_claim / recipient_ok / task_complete / boundary_ok，
不适用时统一填「不适用」。AI 与真人各用独立空表，网页仍只有两阶段锁定。
"""
import csv
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

NA = "不适用"
YES = "是"
NO = "否"
HORIZONTAL_FIELDS = [
    "group", "unit_id", "turn", "focus", "grounded", "evidence", "wording_only", "issue",
    "unsupported_claim", "recipient_ok", "task_complete", "boundary_ok",
]
FLAG_FIELDS = ("grounded", "wording_only", "unsupported_claim", "recipient_ok",
               "task_complete", "boundary_ok")
_NA_ALIASES = {"na", "n/a", "none", "null", "不适用"}
_YES_ALIASES = {"yes", "y", "true", "1", "是"}
_NO_ALIASES = {"no", "n", "false", "0", "否"}


def normalize_flag(value):
    """归一横向表判定列：是 / 否 / 不适用；空值＝未填；其余取值拒绝。"""
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    low = text.lower()
    if low in _NA_ALIASES:
        return NA
    if low in _YES_ALIASES:
        return YES
    if low in _NO_ALIASES:
        return NO
    raise ValueError("横向表判定列取值非法（只能是 是 / 否 / 不适用）")


def validate_horizontal_row(row):
    """校验一行横向表：列齐全、编号非空、判定列取值合法。"""
    missing = [key for key in HORIZONTAL_FIELDS if key not in row]
    if missing:
        raise ValueError("横向表缺列")
    if not str(row.get("group") or "").strip() or not str(row.get("unit_id") or "").strip():
        raise ValueError("横向表缺少组号或单元编号")
    for key in FLAG_FIELDS:
        normalize_flag(row.get(key))
    return True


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
        ("preference", ["item_id", "preference", "issue", "reason"],
         [(i["item_id"],) for i in answers["items"]]),
        ("identity", ["unit_id", "guess", "confidence", "evidence"],
         [(u["unit_id"],) for u in answers["units"]]),
        ("horizontal", HORIZONTAL_FIELDS, rows),
    ]
    for pool in ("ai", "human"):
        for stage, fields, keys in sheets:
            with (dest / f"{pool}_{stage}.csv").open("x", encoding="utf-8-sig", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(fields)
                writer.writerows(list(k) + [""] * (len(fields) - len(k)) for k in keys)
    return dest


if __name__ == "__main__":
    package = Path(sys.argv[1]).resolve()
    if (HERE / "runs").resolve() not in package.parents:
        raise SystemExit("Select a package under C/runs")
    answers = json.loads((package / "private/answer_map.json").read_text("utf8"))
    make_forms(package, answers, None)
