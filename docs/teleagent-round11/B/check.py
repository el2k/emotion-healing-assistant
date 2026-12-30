# -*- coding: utf-8 -*-
"""第十一轮 B 组 · 收件人、事实与追问的离线反例审计。独立进程运行。

先独立标注（cases.jsonl），再回放真实决策与生成后检查。比较 REPLY_GROUNDING_ENABLED
关/开两模式：行为、权限、事实主体、关系与下一轮状态必须不变；接地只允许在适用路径
新增一次重写。默认复核六人范围与 anime 回退。--all 复核所有内置角色。重写用本地假回复模拟，不调真实模型。
"""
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
ALL_ROLES = (*ROLES, "anime")
FULL = "--all" in sys.argv
FIELDS = set("pair_id variant history text act intent emotion candidate expected why".split())
EXP_KEYS = {"recipient_draft", "allow_question", "kb", "verdict"}
VERDICTS = {"pass", "revise", "block", "ambiguous"}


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
                  RESPONSE_FOCUS_ENABLED="true", TURN_PLAN_ENABLED="true",
                  ROLE_FOCUS_ALL_ENABLED=str(FULL).lower(), ROLE_ATTENTION_ENABLED="true")
exists = Path.exists
with patch.object(Path, "exists", lambda path: path.name != ".env" and exists(path)):
    from app.config import settings
from app import personas
from app.services import (dialog_policy, dialogue_engine, llm_reply, reply_grounding,
                          response_focus, role_card, turn_plan)

if FULL:
    ROLES = ALL_ROLES = tuple(p["id"] for p in personas.PERSONAS)

GROUNDING_REASONS = set(reply_grounding.REASONS)
SWITCH_FOUND = hasattr(settings, "REPLY_GROUNDING_ENABLED")


def step(pid, text, history, prior, row):
    em = {"emotion_type": row.get("emotion", "平静"), "dialogue_act": row.get("act", "chat")}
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
    settings.REPLY_GROUNDING_ENABLED = flag
    history, state = [], {}
    for msg in deepcopy(row["history"]):
        if msg["role"] == "user":
            _, state, _ = step(pid, msg["content"], history, state, {})
        history.append(msg)
    decision, state, prompt = step(pid, row["text"], history, state, row)
    return decision, state, prompt, history


def verdict_of(candidate, decision, history, text):
    violation = llm_reply._policy_violation(candidate, decision)
    revision = llm_reply._needs_revision(candidate, decision, history, text)
    verdict = "block" if violation else ("revise" if revision else "pass")
    return verdict, violation, revision


def audit(pid, row):
    d0, s0, p0, hist = replay(pid, row, False)
    cand, text = row["candidate"], row["text"]
    settings.REPLY_GROUNDING_ENABLED = False
    v0, viol0, rev0 = verdict_of(cand, d0, hist, text)
    d1, s1, p1, _ = replay(pid, row, True)
    settings.REPLY_GROUNDING_ENABLED = True
    v1, viol1, rev1 = verdict_of(cand, d1, hist, text)
    issues = []
    # 开关不变量（所有角色）：接地不得改变决策、状态、提示与硬拦截。
    if d0 != d1:
        issues.append("decision_changed_by_switch")
    if s0 != s1:
        issues.append("state_changed_by_switch")
    if p0 != p1:
        issues.append("prompt_changed_by_switch")
    if viol0 != viol1:
        issues.append("violation_changed_by_switch")
    if rev0 and rev1 != rev0:
        issues.append("revision_altered_by_switch")
    grounding_added = bool(not rev0 and rev1 in GROUNDING_REASONS)
    if not rev0 and rev1 and rev1 not in GROUNDING_REASONS:
        issues.append("unexpected_new_revision")
    if pid not in ROLES and (rev1 != rev0 or v1 != v0):
        issues.append("anime_switch_changed_check")
    # 试点期望（按关闭接地的基础管线标注）。
    exp = row["expected"]
    card = d0["card"]
    mismatch = {}
    if pid in ROLES:
        actual = {"recipient_draft": bool(card.get("recipient_draft")),
                  "allow_question": d0["allow_question"], "kb": d0["kb"]}
        for key in ("recipient_draft", "allow_question", "kb"):
            want = exp[key]
            if want is not None and actual[key] != want:
                issues.append(key + "_mismatch")
                mismatch[key] = {"expected": want, "actual": actual[key]}
        if exp["verdict"] != "ambiguous" and v0 != exp["verdict"]:
            issues.append("verdict_mismatch")
            mismatch["verdict"] = {"expected": exp["verdict"], "actual": v0}
    return dict(case=row["pair_id"] + "." + row["variant"], role=pid,
                behavior=d0["behavior"], reason=d0.get("reason"),
                recipient_draft=bool(card.get("recipient_draft")),
                allow_question=d0["allow_question"], kb=d0["kb"],
                subject=card.get("subject"), stage=card.get("stage"),
                delivery=card.get("delivery"), move=card.get("move"),
                fact_limits=card.get("fact_limits", []), distance=s0.get("distance"),
                advice_preference=s0.get("advice_preference"),
                question_preference=s0.get("question_preference"),
                verdict_off=v0, verdict_on=v1,
                violation_off=viol0, revision_off=rev0,
                violation_on=viol1, revision_on=rev1,
                grounding_added=grounding_added, expected=exp,
                mismatch=mismatch, issues=issues)


def run_sync(coro):
    """同步驱动协程：假回复不含真实 I/O 挂起，无需事件循环（避免回环 socket）。"""
    try:
        while True:
            coro.send(None)
    except StopIteration as exc:
        return exc.value


def simulate_revision(pid, row, fake_reply, flag):
    """用本地假回复模拟一次有界重写，验证预算、理由注入与旧稿不泄漏。"""
    settings.REPLY_GROUNDING_ENABLED = flag
    d, _, _, hist = replay(pid, row, flag)
    cand, text = row["candidate"], row["text"]
    reason = llm_reply._needs_revision(cand, d, hist, text)
    calls = []

    async def fake_chat(messages, *, scene, **kwargs):
        calls.append({"scene": scene, "messages": deepcopy(messages)})
        return fake_reply, {"total_tokens": 1}

    emotion = {"emotion_type": row.get("emotion", "平静")}
    messages = llm_reply._build_messages(emotion, text, hist, "",
                                         row.get("intent", "倾诉"), pid)
    with patch.object(llm_reply.llm_client, "configured", lambda: True), \
            patch.object(llm_reply.llm_client, "chat", fake_chat):
        fixed, rev = run_sync(
            llm_reply._revise_if_needed(cand, messages, d, hist, text, "fake-model"))
    revision_msgs = next((c["messages"] for c in calls if c["scene"] == "reply_revision"), [])
    return dict(case=row["pair_id"] + "." + row["variant"], role=pid, flag=flag,
                fake_reply=fake_reply, reason=reason,
                calls=[c["scene"] for c in calls],
                revision_calls=sum(c["scene"] == "reply_revision" for c in calls),
                reason_present=any(m.get("content") == reason for m in revision_msgs),
                draft_leaked=any(cand in m.get("content", "") for m in revision_msgs),
                returned=fixed, accepted=bool(fixed) and fixed == fake_reply,
                revision_success=(rev or {}).get("success"),
                grounding=(rev or {}).get("grounding"))


def draft_history_check(pid, row):
    d, _, _, hist = replay(pid, row, False)
    kept = llm_reply._draft_history(hist, d, row["text"])
    return dict(case=row["pair_id"] + "." + row["variant"], role=pid,
                recipient_draft=bool(d["card"].get("recipient_draft")),
                input_roles=[m["role"] for m in hist],
                kept_roles=[m["role"] for m in kept],
                kept_user_only=bool(kept) and all(m["role"] == "user" for m in kept))


SIM_SPEC = [
    ("grounding_mind.a", "nuan", True, "嗯，换座位了。"),
    ("extra_promise.b", "nuan", False, "老师，明天交作业。"),
    ("second_question.b", "nuan", False, "请问能否寄存行李？"),
]
DH_SPEC = ["draft_history_edit.a", "draft_history_edit.b", "assistant_contamination.b"]


def main():
    cases = [json.loads(line) for line in
             (HERE / "cases.jsonl").read_text("utf8").splitlines() if line.strip()]
    pairs = defaultdict(list)
    for row in cases:
        if set(row) != FIELDS or not row["why"]:
            raise ValueError("invalid case fields: " + str(row.get("pair_id")))
        if set(row["expected"]) != EXP_KEYS or row["expected"]["verdict"] not in VERDICTS:
            raise ValueError("invalid expected: " + row["pair_id"])
        pairs[row["pair_id"]].append(row["variant"])
    if len(pairs) < 24 or any(sorted(v) != ["a", "b"] for v in pairs.values()):
        raise ValueError("incomplete pairs")
    if set(response_focus.active_roles()) != set(ROLES):
        raise ValueError("pilot set changed")
    by_case = {r["pair_id"] + "." + r["variant"]: r for r in cases}
    records = [audit(pid, row) for row in cases for pid in ALL_ROLES]
    sims = []
    for case, pid, flag, good in SIM_SPEC:
        row = by_case[case]
        sims.append(simulate_revision(pid, row, good, flag))
        sims.append(simulate_revision(pid, row, row["candidate"], flag))  # 假回复仍违规
    dh = [draft_history_check("nuan", by_case[c]) for c in DH_SPEC]
    counts = Counter(issue for r in records for issue in r["issues"])
    summary = dict(pairs=len(pairs), cases=len(cases), comparisons=len(records),
                   switch_found=SWITCH_FOUND,
                   grounding_added=sum(r["grounding_added"] for r in records),
                   ambiguous=sum(r["expected"]["verdict"] == "ambiguous" for r in records),
                   issues=dict(counts))
    data = dict(summary=summary, records=records,
                revision_simulations=sims, draft_history_checks=dh)
    if FULL:
        print(json.dumps(summary, ensure_ascii=False))
        print([(r["case"], r["role"], r["issues"]) for r in records if r["issues"]][:8])
        return int(bool(counts))
    (HERE / "results.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf8")
    print(json.dumps(summary, ensure_ascii=False))
    for issue in counts:
        print(issue, sorted(set(r["case"] + "@" + r["role"]
                                for r in records if issue in r["issues"])))
    print("grounding_added_cases",
          sorted(set(r["case"] + "@" + r["role"] for r in records if r["grounding_added"])))
    return int(bool(counts))


if __name__ == "__main__":
    sys.exit(main())