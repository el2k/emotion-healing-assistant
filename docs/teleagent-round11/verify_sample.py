"""Verify the local R11 trial offline. Never reshuffle a scored package."""
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent / "C"
RUN = HERE / "runs/eval11"
PRIVATE = RUN / "private"
SPEC = HERE / "private/holdout.json"
PACKAGE = RUN / "package"
ANONYMOUS = RUN / "anonymous"


def lines(path):
    return [json.loads(line) for line in path.read_text("utf8").splitlines()]


def read(path):
    return json.loads(path.read_text("utf8"))


def collect():
    versions = {"r10": [], "r11": []}
    usage = []
    digest = hashlib.sha256(SPEC.read_bytes()).hexdigest()
    for i in range(8):
        rows = lines(PRIVATE / f"s{i}.jsonl")
        assert len(rows) == 18 and len({r["trace_id"] for r in rows}) == 18
        path = ROOT / ".temp/trial-eval11" / f"s{i}.sqlite"
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
            assert db.execute("select count(*) from messages where role='assistant'").fetchone()[0] == 18
            for row in rows:
                assert row["spec_sha256"] == digest and row["grounding"] == bool(i%2)
                message = db.execute("select content from messages where trace_id=? and role='assistant'",
                                     (row["trace_id"],)).fetchone()
                assert message and message[0] == row["reply"]
                nodes = {k: json.loads(v or "{}") for k, v in db.execute(
                    "select node_key,detail from agent_trace_logs where trace_id=?", (row["trace_id"],))}
                reply = nodes["LLM_REPLY"]
                assert nodes["LLM_EMOTION"]["model"] == row["model"] == "qwen4-35b-a3b"
                assert reply["source"] == row["reply_source"]
                if reply["route"] == "crisis":
                    assert not reply.get("model") and reply["source"] == "template"
                else:
                    assert reply.get("model") == row["model"]
                assert row["switch"] == ("r11" if i % 2 else "r10")
                row.update(plan=nodes["DIALOG_FLOW"], source_detail=reply)
                versions[row["switch"]].append(row)
            usage.extend(db.execute("select model,scene,success,count(*),sum(total_tokens) "
                                    "from llm_usage_logs group by 1,2,3").fetchall())
    for rows in versions.values():
        assert len(rows) == 72 and len({r["session_id"] for r in rows}) == 24
        for row in rows:
            history = []
            for prev in rows:
                if prev["session_id"] == row["session_id"] and prev["turn"] < row["turn"]:
                    history.extend([dict(role="user", content=prev["user_text"]),
                                    dict(role="assistant", content=prev["reply"])])
            assert history == row["history_before"]
    return versions, usage


def verify_or_write(versions, usage):
    for version, rows in versions.items():
        path = PRIVATE / f"{version}.jsonl"
        if path.exists():
            assert lines(path) == rows
        else:
            with path.open("x", encoding="utf8") as f:
                for row in rows:
                    print(json.dumps(row, ensure_ascii=False), file=f)
    path = PRIVATE / "usage.json"
    if path.exists():
        assert Counter(map(tuple, read(path))) == Counter(usage)
    else:
        with path.open("x", encoding="utf8") as f:
            json.dump(usage, f, ensure_ascii=False)
    print("Replies", sum(map(len, versions.values())), "calls", sum(r[3] for r in usage),
          "tokens", sum(r[4] for r in usage))


def verify_package():
    if not PACKAGE.exists():
        sys.path.insert(0, str(ROOT / "docs/teleagent-round6/C"))
        import pack
        pack.HERE = HERE
        pack.build_package(spec_path=SPEC, a_path=PRIVATE / "r10.jsonl", b_path=PRIVATE / "r11.jsonl",
                           label_a="round-ten", label_b="round-eleven", model="qwen4-35b-a3b",
                           temperature=.75, out=PACKAGE, seed=secrets.randbits(32),
                           redactions_path=HERE / "redactions.json", data_kind="real_replies")
    ANONYMOUS.mkdir(exist_ok=True)
    for name in ("stage1.jsonl", "stage2.json", "INSTRUCTIONS.txt", "index.html"):
        target = ANONYMOUS / name
        if not target.exists():
            shutil.copyfile(PACKAGE / name, target)
        assert target.read_bytes() == (PACKAGE / name).read_bytes()
    answers = read(PACKAGE / "private/answer_map.json")
    for field, filename in (("stage1_sha256", "stage1.jsonl"), ("stage2_sha256", "stage2.json")):
        # pack.py hashes the LF text before Windows translates line endings.
        content = (ANONYMOUS / filename).read_text("utf8").encode("utf8")
        assert answers[field] == hashlib.sha256(content).hexdigest()
    assert len(answers["items"]) == 24 and len(answers["units"]) == 48
    if not all((PRIVATE / name).exists() for name in ("ai-preference.json", "ai-identity.json")):
        return
    preference = read(PRIVATE / "ai-preference.json")
    identity = read(PRIVATE / "ai-identity.json")
    assert preference["locked"] and identity["locked"]
    assert preference["stage1"] == answers["stage1_sha256"]
    assert identity["stage2"] == answers["stage2_sha256"]
    votes = preference["votes"]
    guesses = identity["answers"]
    assert len(votes) == 24 and len(guesses) == 48
    def winner(item):
        choice = votes[item["item_id"]]["choice"]
        return "tie" if choice == "T" else item["sides"][{"L": "left", "R": "right"}[choice]]
    print("AI preference", dict(Counter(map(winner, answers["items"]))))
    print("Identity", dict(Counter(u["version"] for u in answers["units"]
                                    if guesses[u["unit_id"]] == u["persona_id"])))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions for verification")
    versions, usage = collect()
    verify_or_write(versions, usage)
    for version, rows in versions.items():
        print(version, dict(Counter(r["reply_source"] for r in rows)),
              "draft", sum(r["plan"].get("delivery") == "draft" for r in rows),
              "grounding", sum(bool((r["source_detail"].get("revision") or {}).get("grounding"))
                               for r in rows))
    verify_package()
