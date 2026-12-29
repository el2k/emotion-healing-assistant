"""Replay stored inputs with both settings locally. Round ten, offline R9 comparison."""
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
    settings.TURN_PLAN_ENABLED = True
    settings.ROLE_ATTENTION_ENABLED = enabled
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
            cue=(a.get("response_focus") or {}).get("cue"),
            matched=(a.get("response_focus") or {}).get("matched"),
            limits=a.get("fact_limits", []),move=a["move"],stage=a["stage"],
            feasibility=bool(a.get("feasibility")), recipient=bool(a.get("recipient_draft")),
            approach=(a.get("approach") or {}).get("kind"),
            behavior=d["behavior"], mode=a.get("delivery"), voice=bool(a.get("voice")),
            subject=a["subject"], focus=(a.get("response_focus") or {}).get("scene"))
    assert len(results) == 72 and len(states) == 24
    return results


def main():
    if not DATA.is_file() or not (ROOT / ".temp/trial-eval09").is_dir():
        raise SystemExit("本机缺少第九轮私有存档或临时数据库，未执行历史回放。"
                         "换机请按 docs/teleagent-round10/README.md 运行公开的离线测试。")
    rows = [json.loads(line) for line in DATA.read_text("utf8").splitlines()]
    for r in rows:
        r["hints"] = hints(r)
    off, on = replay(rows, False), replay(rows, True)

    for key in off:
        stable = off[key].keys() - {"cue","matched"}
        assert all(off[key][field] == on[key][field] for field in stable)
        if on[key]["cue"]:
            assert off[key]["matched"] is False and on[key]["matched"]
        else:
            assert off[key] == on[key]
    for label, plans in [("off", off), ("on", on)]:
        print(label, "scene matches", dict(Counter(p["matched"] for p in plans.values())))
    print("changed", dict(Counter(p["cue"] for p in on.values() if p["cue"])))
    print("invariants OK", len(on))


if __name__ == "__main__":
    main()
