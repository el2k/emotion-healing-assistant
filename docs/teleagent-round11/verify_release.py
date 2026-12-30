"""Replay the four archived input sequences for all cards, offline, without printing prompts."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
archive = HERE / "C/runs/eval11/private/r11.jsonl"
if not archive.exists():
    raise SystemExit("Private archive unavailable. Use backend/tests/test_role_release.py instead.")
if not __debug__:
    raise SystemExit("Enable assertions")
groups = {}
for line in archive.read_text("utf8").splitlines():
    row = json.loads(line)
    group = groups.setdefault(row["case_id"], {})
    text = group.setdefault(row["turn"], row["user_text"])
    assert text == row["user_text"]
assert len(groups) == 4 and all(len(g) == 3 for g in groups.values())

sys.path.insert(0, str(HERE / "B"))
sys.argv.append("--all")
import check  # installs DB, dotenv and network isolation before importing app

expected = sorted([(False, False, False)] * 2 + [(False, True, True), (True, True, True)])
total = drafts = 0
assert len(check.ROLES) == 30
for pid in check.ROLES:
    rhythm = check.personas.get(pid)["rhythm"]
    sequences = []
    for group in groups.values():
        lines = [group[t] for t in sorted(group)]
        rows = check.dialogue_engine.preview(pid, rhythm, lines)["results"]
        assert len(rows) == 3
        flags = tuple(row["recipient_draft"] for row in rows)
        sequences.append(flags)
        for row in rows:
            if row["recipient_draft"]:
                assert row["delivery"] == "draft" and not row["kb"] and not row["question"]
        total += len(rows)
        drafts += sum(flags)
    assert sorted(sequences) == expected, pid
print("Preview only", len(check.ROLES), "roles", total, "decisions", drafts, "drafts")
