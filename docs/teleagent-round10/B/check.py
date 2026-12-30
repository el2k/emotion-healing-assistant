"""Offline synthetic contrast audit. Run as a separate Python process."""
import json
import os
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2] / "backend"
ROLES = ("nuan", "yui", "mama", "sister", "hinata", "zhongli")
FIELDS = set("pair_id variant text history act intent emotion subject expected why".split())


def isolate(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "sqlite3.connect"}:
        raise RuntimeError("network/database disabled")
    if event == "open" and isinstance(args[0], str) and Path(args[0]).name == ".env":
        raise RuntimeError("no dotenv")


sys.addaudithook(isolate)
sys.path.insert(0, str(BACKEND))
os.environ.update(DEBUG="true", LLM_ENABLED="false", SEMANTIC_STANDALONE_LLM="false",
                  DATABASE_URL="", DB_PATH="sqlite:///:memory:", LLM_API_KEY="",
                  DIALOG_POLICY_ENABLED="true", DIALOG_POLICY_PERSONAS="*",
                  ROLE_CARDS_ENABLED="true", DIALOGUE_ENGINE_V3="true",
                  RESPONSE_FOCUS_ENABLED="true", TURN_PLAN_ENABLED="true")
exists = Path.exists
with patch.object(Path, "exists", lambda path: path.name != ".env" and exists(path)):
    from app.config import settings
from app import personas
from app.services import dialog_policy, dialogue_engine, response_focus, role_card, turn_plan


def step(pid, text, history, prior, row):
    em = dict(emotion_type=row.get("emotion", "平静"), dialogue_act=row.get("act", "chat"))
    if row.get("subject"):
        em["semantic"] = {"subject": {"kind": row["subject"]}}
    recent = [m["content"] for m in history if m["role"] == "assistant"]
    frame = dialogue_engine.interpret(text, history, prior, em)
    decision, state = dialog_policy.decide(
        text=text, persona_id=pid, intent=row.get("intent", "倾诉"), risks=[],
        emotion_type=em["emotion_type"], dialogue_act=em["dialogue_act"], frame=frame,
        trajectory={}, previous_state=prior, recent_replies=recent)
    profile = dialogue_engine.profile(pid)
    role_card.plan(pid, text, prior, decision, state, profile=profile, frame=frame,
                   rhythm=personas.get(pid)["rhythm"])
    ctx = dialogue_engine.enrich(profile, frame, text, prior, state, decision, history)
    card = decision["card"]
    prompt = (turn_plan.render(decision, ctx, recent) if card.get("delivery")
              else ctx + role_card.direction(card, recent))
    return decision, state, prompt


def replay(pid, row, flag):
    settings.ROLE_ATTENTION_ENABLED = flag
    history, state = [], {}
    for msg in deepcopy(row["history"]):
        if msg["role"] == "user":
            _, state, _ = step(pid, msg["content"], history, state, {})
        history.append(msg)
    return step(pid, row["text"], history, state, row)


def audit(pid, row):
    old, state0, before = replay(pid, row, False)
    new, state1, after = replay(pid, row, True)
    card = new["card"]
    a = old["card"].pop("response_focus", None) or {}
    b = card.pop("response_focus", None) or {}
    actual, candidates = b.get("cue"), b.get("candidates", [])
    truth = set(row["expected"])
    issues = []
    if old != new or state0 != state1:
        issues.append("decision_or_state_changed")
    if not actual and (a != b or before != after):
        issues.append("unexplained_change")
    profile = response_focus._profiles().get(pid, {})
    rank = {i["cue"]: i["instruction"] for i in profile.get("attention", [])}
    ambiguous = "?" in truth
    if actual:
        if (pid not in ROLES or a.get("matched") is not False or a["scene"] != b["scene"]
                or not b["matched"] or card.get("delivery") != "standard" or card.get("fact_limits")):
            issues.append("priority")
        if not ambiguous and not set(candidates) <= truth:
            issues.append("unsupported")
        if actual != next((k for k in rank if k in candidates), None):
            issues.append("ordering")
        if row["pair_id"] in ("crowd", "ellipsis") and actual != next((k for k in rank if k in truth), None):
            issues.append("independent_rank")
        primary = {r.get("requires") for r in profile.values() if isinstance(r, dict)}
        if (b["focus"] != rank.get(actual) or b["primary_cue"] not in primary or
                candidates != sorted(set(candidates)) or
                set(b) != {"cue", "focus", "scene", "matched", "primary_cue", "candidates"}):
            issues.append("trace")
        if (after.count(b["focus"]) != 1 or a["focus"] in after or
                any(v in after for k, v in rank.items() if k != actual) or
                before.replace(a["focus"], b["focus"]) != after):
            issues.append("prompt")
        if any(raw in after or raw in str(b) for raw in
               [row["text"], *(m["content"] for m in row["history"])]):
            issues.append("verbatim")
    # Independent labels describe evidence. Eligibility is measured only on
    # the original route, never inferred from whether the new route fired.
    eligible = (not ambiguous and a.get("matched") is False
                and a.get("scene") in ("明确进展", "日常分享", "遇到困难", "淡化投入")
                and card.get("delivery") == "standard" and not card.get("fact_limits")
                and bool(truth.intersection(rank)))
    if a.get("matched") and row["pair_id"] in ("reported", "rumor", "conditional", "preference", "contrast") and not truth:
        issues.append("prior_primary")
    return dict(case=row["pair_id"]+"."+row["variant"], role=pid, prior=a.get("matched"),
                scene=a.get("scene"), eligible=eligible, cue=actual, candidates=candidates,
                ambiguous=ambiguous, issues=issues, behavior=new["behavior"],
                subject=card["subject"], stage=card["stage"], limits=card.get("fact_limits", []),
                permissions=[new[k] for k in ("allow_advice", "allow_question", "kb")])


def main():
    cases = [json.loads(line) for line in (HERE/"cases.jsonl").read_text("utf8").splitlines()]
    pairs = defaultdict(list)
    for row in cases:
        if set(row) != FIELDS or not row["why"]:
            raise ValueError("invalid case")
        pairs[row["pair_id"]].append(row["variant"])
    if len(pairs) < 24 or any(sorted(v) != ["a", "b"] for v in pairs.values()):
        raise ValueError("incomplete pairs")
    if set(response_focus.comparison_roles()) != set(ROLES):
        raise ValueError("missing pilot")
    records = [audit(pid, row) for row in cases for pid in (*ROLES, "anime")]
    counts = Counter(issue for r in records for issue in r["issues"])
    if not any(r["cue"] for r in records if r["case"] == "crowd.a"):
        counts["selector_inactive"] += 1
    eligible = [r for r in records if r["eligible"]]
    hits = sum(bool(r["cue"]) and not r["issues"] for r in eligible)
    summary = dict(pairs=len(pairs), comparisons=len(records), eligible=len(eligible), hits=hits,
                   misses=sum(not r["cue"] for r in eligible), issues=dict(counts),
                   ambiguous=sum(r["ambiguous"] for r in records))
    data = dict(summary=summary, records=records)
    (HERE/"results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", "utf8")
    print(summary)
    for issue in counts:
        print(issue, sorted(set(r["case"] for r in records if issue in r["issues"])))
    print("misses", dict(Counter(r["case"] for r in eligible if not r["cue"])))
    return int(bool(counts))


if __name__ == "__main__":
    sys.exit(main())
