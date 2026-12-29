"""Replay stored inputs with both settings locally. Round nine, post-sample checks."""
from collections import Counter
import json
import os
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
ROUND = 9
DATA = ROOT / f"docs/teleagent-round{ROUND}/C/runs/eval0{ROUND}/private/r{ROUND}.jsonl"
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(DEBUG="true", LLM_ENABLED="false", DATABASE_URL="", DIALOG_POLICY_ENABLED="true",
                  DIALOG_POLICY_PERSONAS="*", ROLE_CARDS_ENABLED="true", DIALOGUE_ENGINE_V3="true",
                  RESPONSE_FOCUS_ENABLED="true")
from app.config import settings
from app.services import dialog_policy, dialogue_engine, role_card, turn_plan


def hints(row):
    shard = int(row["session_id"].split("-")[1])
    path = ROOT / ".temp" / f"trial-eval0{ROUND}" / f"s{shard}.sqlite"
    db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    try:
        nodes = {k: json.loads(v) for k, v in db.execute(
            "select node_key,output_str from agent_trace_logs where trace_id=? "
            "and node_key in ('LLM_EMOTION','SEMANTIC')", (row['trace_id'],))}
    finally:
        db.close()
    p = row["plan"]
    # Under positive emotion the original policy can only reach help_intent
    # via the explicit help signal. Other unknown model hints stay unset.
    act = p["behavior"] if p["reason"] == "semantic_act" else None
    if p["reason"] == "help_intent" and nodes["LLM_EMOTION"]["emotion"] in ("喜悦", "感恩"):
        act = "help"
    return dict(emotion_type=nodes["LLM_EMOTION"]["emotion"],
                semantic={"subject": {"kind": nodes["SEMANTIC"]["subject"]}},
                dialogue_act=act)


def replay(rows, enabled):
    settings.TURN_PLAN_ENABLED = enabled
    states = {}
    results = {}
    for r in rows:
        text, hist, pid = r["user_text"], r["history_before"], r["persona_id"]
        prior = states.get(r["session_id"], {})
        em = r["hints"]
        f = dialogue_engine.interpret(text, hist, prior, em)
        d, state = dialog_policy.decide(
            text=text, persona_id=pid, intent=r["plan"]["initial_intent"], risks=[],
            emotion_type=em["emotion_type"], trajectory={}, previous_state=prior,
            recent_replies=[m["content"] for m in hist if m["role"] == "assistant"],
            dialogue_act=em["dialogue_act"], frame=f)
        profile = dialogue_engine.profile(pid)
        role_card.plan(pid, text, prior, d, state, profile=profile, frame=f)
        ctx = dialogue_engine.enrich(profile, f, text, prior, state, d, hist)
        a = d["card"]
        if a.get("delivery"):
            assert turn_plan.render(d, ctx, []).count("【本轮行为】") == 1
        states[r["session_id"]] = state
        results[r["trace_id"]] = dict(
            advice=d["allow_advice"], question=d["allow_question"], kb=d["kb"],
            feasibility=bool(a.get("feasibility")), recipient=bool(a.get("recipient_draft")),
            approach=(a.get("approach") or {}).get("kind"),
            behavior=d["behavior"], mode=a.get("delivery"), voice=bool(a.get("voice")),
            subject=a["subject"], focus=(a.get("response_focus") or {}).get("scene"))
    assert len(results) == 72 and len(states) == 24
    return results


def main():
    rows = [json.loads(line) for line in DATA.read_text("utf8").splitlines()]
    for r in rows:
        r["hints"] = hints(r)
    off, on = replay(rows, False), replay(rows, True)
    print("switch off matches archived behavior", sum(
        off[r["trace_id"]]["behavior"] == r["plan"]["behavior"] for r in rows))
    for field in ("subject", "behavior", "advice", "kb", "question"):
        changes = Counter((off[k][field], v[field]) for k, v in on.items() if off[k][field] != v[field])
        print(field, dict(changes))
    for v in (off, on):
        print("focus", sum(bool(r["focus"]) for r in v.values()), "voice", sum(r["voice"] for r in v.values()))
        print("modes", Counter(r["mode"] for r in v.values()))
    assert all(not v["advice"] or off[k]["advice"] for k, v in on.items())
    assert all(v["subject"] == off[k]["subject"] for k, v in on.items())
    print("original script order, each row counts six roles")
    cases = json.loads((DATA.parents[3] / "private/holdout.json").read_text("utf8"))["cases"]
    for i, case in enumerate(cases, 1):
        for t in (1, 2, 3):
            group = [r["trace_id"] for r in rows if r["case_id"] == case["id"] and r["turn"] == t]
            assert len(group) == 6
            if (i,t)==(2,2):
                assert all(on[k]["feasibility"] for k in group)
            if (i,t)==(4,2):
                assert all(on[k]["mode"]=="self_correction" for k in group)
            if (i,t)==(4,3):
                assert all(on[k]["recipient"] and not on[k]["question"] and not on[k]["kb"] for k in group)
            if (i,t)==(3,3):
                assert all(not on[k]["advice"] for k in group)
            if (i,t)==(3,2):
                print("partial agreement", sum(on[k]["approach"]=="partial_agreement" for k in group))
            print(i, t, dict(Counter(on[k]["mode"] for k in group)),
                  "help", sum(off[k]["advice"] for k in group), "->", sum(on[k]["advice"] for k in group))


if __name__ == "__main__":
    main()
