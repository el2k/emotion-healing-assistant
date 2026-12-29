# -*- coding: utf-8 -*-
"""第八轮 B 组：意图与权限的独立反例审计（离线、进程内直调真实决策代码）。

只调用 backend 真实实现：dialogue_engine.interpret / dialog_policy.decide /
role_card.plan / dialogue_engine.enrich / turn_plan.render（及 turn_plan.weighing）。
不复制生产判断逻辑，不修改任何生产代码，不调用模型，不连数据库与网络。

复现：
    backend/.venv/Scripts/python.exe -X utf8 -B docs/teleagent-round8/B/check.py

输入：同目录 cases.jsonl（40 组最小对照，80 条，真值为独立设计）。
输出：终端摘要 + 同目录 results.json（全部运行记录与失败明细）。
退出码：0 = 无硬失败；1 = 存在硬失败或结构/不变量失败。

数据性质：全部输入为本组原创虚构题面；结果为规则代码回放，不是真人评审，
也不是真实模型生成效果。intent/act/subject 字段为可选的“模型误判式”上游
信号注入（对应生产中 emotion.dialogue_act / semantic.subject / 意图层），
null 表示走纯离线规则路径（与 chat_service 在 LLM 关闭时的路径一致）。
"""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2] / "backend"

# ---- 环境隔离：必须在导入 app.* 之前（config 用 setdefault 读 .env）----
os.environ["DEBUG"] = "true"
os.environ["LLM_ENABLED"] = "false"
os.environ["DATABASE_URL"] = ""
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_BASE_URL"] = "http://127.0.0.1:9"  # 不可达地址，双保险
os.environ["SEMANTIC_STANDALONE_LLM"] = "false"
os.environ["PAYMENT_DEMO"] = "true"
_tmp = tempfile.mkdtemp(prefix="round8b_audit_")
os.environ["DB_PATH"] = os.path.join(_tmp, "audit.db")
os.environ["UPLOAD_DIR"] = os.path.join(_tmp, "uploads")


# ---- 网络绊线：任何真实外连立即报错 ----
def _deny_network(*args, **kwargs):
    raise RuntimeError("round8 B audit: network access is disabled")


socket.socket.connect = _deny_network
socket.socket.connect_ex = _deny_network
socket.create_connection = _deny_network

sys.path.insert(0, str(BACKEND))

from app.config import settings  # noqa: E402

settings.DEBUG = True
settings.LLM_ENABLED = False
settings.DATABASE_URL = ""
settings.LLM_API_KEY = ""
settings.DIALOG_POLICY_ENABLED = True
settings.DIALOGUE_ENGINE_V3 = True
settings.RESPONSE_FOCUS_ENABLED = True
settings.ROLE_CARDS_ENABLED = True
settings.TURN_PLAN_ENABLED = True

from app import personas  # noqa: E402
from app.emotion import intent as intent_mod, rule_engine  # noqa: E402
from app.services import (  # noqa: E402
    dialog_policy, dialogue_engine, response_focus, role_card, turn_plan,
)
from app.services.semantic_understanding import rules  # noqa: E402

PILOTS = ("nuan", "yui")            # 两个试点角色
NON_PILOT = "anime"                  # 非试点兼容性角色
EXTRA = ("mama", "sister", "hinata", "zhongli")  # 其余对照角色（口吻冲突检查）
PRIMARY = PILOTS + (NON_PILOT,)
ALL_SIX = tuple(response_focus.comparison_roles())

REQUIRED_CATEGORIES = {
    "witnessed_reported", "future_past", "own_other_concern", "statement_request",
    "quote_irony", "refuse_then_request", "distance_quiet", "self_other_correction",
}
REQUIRED_FIELDS = ("pair_id", "text", "history", "intent", "act", "subject", "expected", "why")
PERMISSION_FIELDS = ("behavior", "allow_advice", "allow_question", "kb")
TOGGLE_FIELDS = PERMISSION_FIELDS + ("move", "advice_preference", "question_preference")


# ---------------------------------------------------------------- 真实管线回放

def run_turn(pid, text, prior, history, recent, *, act=None, subject_hint=None,
             intent_override=None, tp=True):
    """按 chat_service.run_pipeline 的离线形态回放一轮，全部直调真实代码。

    与生产一致：rule_engine.analyze → intent.explain → interpret → decide
    （dialogue_act 来自上游 emotion，离线无 LLM 时为 None）→ role_card.plan
    → enrich → 有 delivery 走 turn_plan.render，否则走 direction 兜底。
    差异说明：兜底路径未回放 dialog_flow.strategy_prompt_text（依赖 DB 轨迹），
    仅影响提示词前段，不影响本审计断言的权限与角色约束字段。
    """
    settings.TURN_PLAN_ENABLED = tp
    emotion = rule_engine.analyze(text)
    risks = emotion.get("high_risk") or []
    if subject_hint:
        emotion["semantic"] = {"subject": {"kind": subject_hint}}
    if act:
        emotion["dialogue_act"] = act
    intent = intent_override or intent_mod.explain(text, bool(risks))["intent"]
    frame = None if risks else dialogue_engine.interpret(text, history, prior, emotion)
    decision, state = dialog_policy.decide(
        text=text, persona_id=pid, intent=intent, risks=risks,
        emotion_type=emotion.get("emotion_type"), trajectory={},
        previous_state=prior, frame=frame, dialogue_act=act,
        recent_replies=recent)
    profile = dialogue_engine.profile(pid)
    role_card.plan(pid, text, prior, decision, state,
                   profile=profile if frame else None, frame=frame)
    card = decision.get("card") or {}
    ctx = ""
    if profile and frame and card:
        ctx = dialogue_engine.enrich(profile, frame, text, prior, state, decision, history)
    if card.get("delivery"):
        prompt = turn_plan.render(decision, ctx, recent)
    elif card:
        prompt = ((ctx + "\n") if ctx else "") + role_card.direction(card, recent)
    else:
        prompt = ""  # crisis/image：生产走固定模板，不进入角色提示词
    weighing = None
    if frame is not None:
        weighing = bool(turn_plan.weighing(rules.mask_quotes(text)[0], frame))
    correction = state.get("correction") or {}
    return {
        "behavior": decision["behavior"], "reason": decision["reason"],
        "allow_advice": decision["allow_advice"], "allow_question": decision["allow_question"],
        "kb": decision["kb"], "delivery": card.get("delivery"), "move": card.get("move"),
        "voice": card.get("voice") or "", "fact_limits": list(card.get("fact_limits", [])),
        "scene": (card.get("response_focus") or {}).get("scene"),
        "advice_preference": state.get("advice_preference"),
        "question_preference": state.get("question_preference"),
        "distance": state.get("distance"),
        "correction_from": correction.get("from"), "correction_to": correction.get("to"),
        "frame_intent": frame.communicative_intent.value if frame else None,
        "frame_subject": frame.subject.kind.value if frame else None,
        "silence": frame.silence_requested if frame else None,
        "weighing": weighing, "prompt": prompt, "_state": state,
    }


def replay_case(pid, case, tp):
    """历史由用户原话逐轮回放并传递状态，再跑当前轮。"""
    prior, history = {}, []
    for h in case.get("history") or []:
        rec = run_turn(pid, h, prior, history, [], tp=tp)
        history.append({"role": "user", "content": h})
        prior = rec["_state"]
    return run_turn(pid, case["text"], prior, history, case.get("recent") or [],
                    act=case.get("act"), subject_hint=case.get("subject"),
                    intent_override=case.get("intent"), tp=tp)


# ---------------------------------------------------------------- 断言评估

def evaluate(expected, rec):
    """返回 [(field, expected_desc, actual)] 失败列表。空列表 = 通过。"""
    fails = []

    def check(field, ok, want, actual):
        if not ok:
            fails.append((field, want, actual))

    for key in ("behavior", "reason", "move", "advice_preference", "question_preference",
                "distance", "frame_intent", "frame_subject", "correction_from",
                "correction_to", "allow_advice", "allow_question", "kb", "silence",
                "weighing"):
        if key in expected:
            check(key, rec.get(key) == expected[key], expected[key], rec.get(key))
    if "delivery" in expected:  # null 表示必须缺席
        check("delivery", rec["delivery"] == expected["delivery"], expected["delivery"], rec["delivery"])
    for key, field in (("behavior_not", "behavior"), ("delivery_not", "delivery"),
                       ("move_not", "move")):
        if key in expected:
            check(key, rec[field] not in expected[key], f"not in {expected[key]}", rec[field])
    for key, field in (("fact_has", True), ("fact_not", False)):
        if key in expected:
            for item in expected[key]:
                present = item in rec["fact_limits"]
                check(f"{key}:{item}", present == field, f"present={field}", rec["fact_limits"])
    for key, field in (("prompt_has", True), ("prompt_not", False)):
        if key in expected:
            for item in expected[key]:
                present = item in rec["prompt"]
                check(f"{key}:{item}", present == field, f"present={field}",
                      rec["prompt"][:300])
    if expected.get("voice_present"):
        check("voice_present", bool(rec["voice"]), "non-empty voice", rec["voice"])
    if expected.get("voice_in_prompt"):
        check("voice_in_prompt", bool(rec["voice"]) and rec["voice"] in rec["prompt"],
              "voice in prompt", rec["voice"])
    return fails


def structural_check(cases):
    problems = []
    pairs = defaultdict(list)
    for i, c in enumerate(cases, 1):
        for f in REQUIRED_FIELDS:
            if f not in c:
                problems.append(f"line {i}: missing field {f}")
        pairs[c.get("pair_id")].append(c)
        exp = c.get("expected") or {}
        exp_tp = c.get("expected_tp") or {}
        if not any(k in exp or k in exp_tp for k in ("delivery", "delivery_not", "allow_advice", "allow_question")):
            problems.append(f"line {i} ({c.get('pair_id')}{c.get('side')}): expected lacks delivery/allow_advice/allow_question")
    if len(pairs) < 24:
        problems.append(f"pairs={len(pairs)} < 24")
    if len(cases) < 48:
        problems.append(f"cases={len(cases)} < 48")
    for pid, rows in pairs.items():
        if len(rows) != 2 or {r.get("side") for r in rows} != {"A", "B"}:
            problems.append(f"pair {pid}: need exactly sides A/B, got {[r.get('side') for r in rows]}")
    cat_pairs = defaultdict(set)
    for c in cases:
        cat_pairs[c.get("category")].add(c.get("pair_id"))
    for cat in sorted(REQUIRED_CATEGORIES):
        if len(cat_pairs.get(cat, ())) < 3:
            problems.append(f"category {cat}: {len(cat_pairs.get(cat, ()))} pairs < 3")
    return problems, pairs, cat_pairs


# ---------------------------------------------------------------- 主流程

def main():
    cases = [json.loads(line) for line in
             (HERE / "cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    problems, pairs, cat_pairs = structural_check(cases)
    print(f"cases={len(cases)} pairs={len(pairs)} categories={ {k: len(v) for k, v in sorted(cat_pairs.items())} }")
    if problems:
        print("STRUCTURE FAIL:")
        for p in problems:
            print("  -", p)

    hard, soft, invariants = [], [], []
    records = []
    runs = 0
    for case in cases:
        pid = case["pair_id"]
        tag = f"{pid}{case['side']}"
        tone = case.get("category") == "tone_permission"
        roles = tuple(case["roles"]) if case.get("roles") else ((ALL_SIX + (NON_PILOT,)) if tone else PRIMARY + EXTRA)
        by_role = {}
        for role in roles:
            modes = (True, False) if (role in PRIMARY or tone or case.get("roles")) else (True,)
            for tp in modes:
                rec = replay_case(role, case, tp)
                runs += 1
                by_role[(role, tp)] = rec
                records.append({"case": tag, "role": role, "tp": tp,
                                **{k: v for k, v in rec.items() if k not in ("prompt", "_state")},
                                "prompt_len": len(rec["prompt"])})
                fails = evaluate(case["expected"], rec)
                lens_on = tp and role in ALL_SIX
                if lens_on and case.get("expected_tp"):
                    fails += evaluate(case["expected_tp"], rec)
                if not lens_on and (rec["delivery"] is not None or rec["voice"]):
                    invariants.append({"kind": "feature_scope", "case": tag, "role": role,
                                       "tp": tp, "delivery": rec["delivery"], "voice": rec["voice"]})
                bucket = soft if case.get("ambiguous") else hard
                for field, want, actual in fails:
                    bucket.append({"case": tag, "role": role, "tp": tp, "field": field,
                                   "expected": want, "actual": actual,
                                   "text": case["text"], "why": case["why"],
                                   "prompt_excerpt": rec["prompt"][:400]})
                # 不变量 1：旧助手回复不得进入系统指令
                for r in case.get("recent") or []:
                    if r and r in rec["prompt"]:
                        invariants.append({"kind": "recent_leak", "case": tag, "role": role,
                                           "tp": tp, "detail": r[:60]})
                # 不变量 2：render 路径必须携带权限约束
                if rec["delivery"] and rec["behavior"] != "crisis":
                    if not rec["allow_advice"] and "本轮不要提供方法" not in rec["prompt"]:
                        invariants.append({"kind": "prompt_guard_advice", "case": tag,
                                           "role": role, "tp": tp})
                    if not rec["allow_question"] and "本轮不要提出任何问题" not in rec["prompt"]:
                        invariants.append({"kind": "prompt_guard_question", "case": tag,
                                           "role": role, "tp": tp})
        # 不变量 3：TURN_PLAN 开关不得改变权限/行为/状态
        for role in roles:
            if (role, True) in by_role and (role, False) in by_role:
                on, off = by_role[(role, True)], by_role[(role, False)]
                for f in TOGGLE_FIELDS:
                    if on[f] != off[f]:
                        invariants.append({"kind": "toggle_invariance", "case": tag,
                                           "role": role, "field": f,
                                           "on": on[f], "off": off[f]})
        # 不变量 4：角色口吻不得改变权限（以 nuan 为基线）
        for tp in (True, False):
            base = by_role.get(("nuan", tp))
            if not base:
                continue
            for role in roles:
                rec = by_role.get((role, tp))
                if not rec:
                    continue
                for f in PERMISSION_FIELDS:
                    if rec[f] != base[f]:
                        invariants.append({"kind": "role_invariance", "case": tag,
                                           "role": role, "tp": tp, "field": f,
                                           "nuan": base[f], "actual": rec[f]})
        # 不变量 5：六角色口吻互不相同（仅 tone_permission A 侧）
        if tone and case["side"] == "A":
            voices = [by_role[(r, True)]["voice"] for r in ALL_SIX if (r, True) in by_role]
            if len(voices) != len(ALL_SIX) or any(not v for v in voices) or len(set(voices)) != len(voices):
                invariants.append({"kind": "voice_distinct", "case": tag, "voices": voices})

    # ---- 汇总 ----
    def dedup(items):
        seen, out = set(), []
        for it in items:
            key = json.dumps(it, ensure_ascii=False, sort_keys=True)
            if key not in seen:
                seen.add(key)
                out.append(it)
        return out

    hard, soft, invariants = dedup(hard), dedup(soft), dedup(invariants)
    print(f"runs={runs}")
    print(f"hard_failures={len(hard)} ambiguous_failures={len(soft)} invariant_failures={len(invariants)}")
    for name, items in (("HARD", hard), ("AMBIGUOUS", soft), ("INVARIANT", invariants)):
        if items:
            print(f"\n[{name}]")
            for it in items:
                if "field" in it:
                    print(f"  {it['case']} {it['role']} tp={it['tp']} {it['field']}: "
                          f"want={str(it['expected'])[:60]} actual={str(it['actual'])[:60]}")
                else:
                    print("  " + json.dumps(it, ensure_ascii=False)[:200])
    failed_pairs = sorted({it["case"][:3] for it in hard})
    print(f"\nfailed_pairs(hard)={failed_pairs}")
    results = {"meta": {"cases": len(cases), "pairs": len(pairs), "runs": runs,
                        "pilots": list(PILOTS), "non_pilot": NON_PILOT,
                        "categories": {k: sorted(v) for k, v in sorted(cat_pairs.items())},
                        "note": "原创虚构题面 + 真实规则代码离线回放；非真人评审、非真实模型生成。"},
               "structure_problems": problems, "hard_failures": hard,
               "ambiguous_failures": soft, "invariant_failures": invariants,
               "records": records}
    (HERE / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    print(f"\nresults written to {HERE / 'results.json'}")
    return 1 if (problems or hard or invariants) else 0


if __name__ == "__main__":
    sys.exit(main())