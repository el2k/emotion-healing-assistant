# -*- coding: utf-8 -*-
"""任务 B 验证器。
模式一（默认，父进程）：
  1) 内存中把 17 张候选替换进原 30 张集合，调用 validate_personality / validate_all；
  2) 核对 identity / guardrails / relationship.boundaries / 示范 ID 与情境 / 权重 / traits 不变；
  3) 把候选放进临时完整目录，单独进程设 PERSONALITY_V3_DIR＋离线开关后跑 preview，
     与 baseline-preview.json 对比同一组开发消息，报告动作/权限差异、实际进入 context 的修改、
     缺失字段、仍然相似的角色。
模式二（--preview-worker，子进程）：导入前配置离线开关，只读推演，输出 JSON。
不改验证器、不改现有基线、不调用模型。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SRC = ROOT / "backend" / "prompts" / "personas_v3_drafts"
OTHER = "anime danheng furina ganyu hutao kakashi klee march7 nahida naruto nezuko paimon raiden sakura succubus venti xiaomei".split()
OFFLINE = dict(LLM_ENABLED="false", DEBUG="true", DATABASE_URL="",
               DIALOG_POLICY_ENABLED="true", DIALOG_POLICY_PERSONAS="*",
               ROLE_CARDS_ENABLED="true", DIALOGUE_ENGINE_V3="true")
CTX_KEYS = ("behavior", "move", "subject", "advice", "question", "stage")


def _setup_path():
    sys.path.insert(0, str(ROOT / "backend"))
    sys.dont_write_bytecode = True


def worker():
    # 父进程已在 env 中配置离线开关与 PERSONALITY_V3_DIR；此处导入前再兜底一次。
    os.environ.update(OFFLINE)
    _setup_path()
    from app import personas
    from app.services import dialogue_engine
    from app.services.personality_engine import load_all, validate_all
    cases = json.loads((HERE.parent / "dev-cases.json").read_text(encoding="utf8"))
    cards = load_all()
    check = validate_all(cards, {p["id"] for p in personas.PERSONAS})
    rows = {}
    for pid in OTHER:
        rows[pid] = {}
        for case in cases:
            res = dialogue_engine.preview(pid, personas.get(pid)["rhythm"], case["turns"])["results"]
            rows[pid][case["id"]] = [{k: r[k] for k in (*CTX_KEYS, "context")} for r in res]
    print(json.dumps({"ok": check.ok, "errors": check.errors, "warnings": check.warnings,
                      "count": len(cards), "rows": rows}, ensure_ascii=False))


def parent():
    os.environ.update(OFFLINE)
    _setup_path()
    from app import personas
    from app.services.personality_engine import load_all, validate_all, validate_personality

    orig = load_all()
    expected = {p["id"] for p in personas.PERSONAS}
    cand, per_card = {}, {}
    for pid in OTHER:
        data = json.loads((HERE / "cards" / f"{pid}.json").read_text(encoding="utf8"))
        card = validate_personality(data, source=f"cards/{pid}.json")
        cand[pid] = card
        per_card[pid] = {"schema_ok": True, "persona_id": card.identity.persona_id,
                         "examples": len(card.dialogue_examples)}
    merged = {**orig, **cand}
    rep = validate_all(merged, expected)

    invariance = []
    for pid in OTHER:
        o, c = orig[pid], cand[pid]
        checks = {
            "identity": o.identity.model_dump() == c.identity.model_dump(),
            "guardrails": o.guardrails.model_dump() == c.guardrails.model_dump(),
            "relationship_boundaries": o.relationship.boundaries == c.relationship.boundaries,
            "relationship_stages": o.relationship.model_dump(exclude={"boundaries"}) == c.relationship.model_dump(exclude={"boundaries"}),
            "demo_ids": [e.id for e in o.dialogue_examples] == [e.id for e in c.dialogue_examples],
            "demo_situations": [e.situation for e in o.dialogue_examples] == [e.situation for e in c.dialogue_examples],
            "demo_turns_verbatim": [e.model_dump() for e in o.dialogue_examples] == [e.model_dump() for e in c.dialogue_examples],
            "weights": o.behavior_preferences.model_dump() == c.behavior_preferences.model_dump(),
            "traits": o.traits.model_dump() == c.traits.model_dump(),
            "personality": o.personality.model_dump() == c.personality.model_dump(),
            "world_knowledge": o.world_knowledge.model_dump() == c.world_knowledge.model_dump(),
        }
        invariance.append({"pid": pid, "all_ok": all(checks.values()),
                           "failed": [k for k, v in checks.items() if not v]})

    # ---- 单独进程 preview ----
    tmp = Path(tempfile.mkdtemp(prefix="r5b_cards_", dir=HERE))
    try:
        for f in SRC.glob("*.json"):
            shutil.copy(f, tmp / f.name)
        for pid in OTHER:
            shutil.copy(HERE / "cards" / f"{pid}.json", tmp / f"{pid}.json")
        env = {**os.environ, **OFFLINE, "PERSONALITY_V3_DIR": str(tmp)}
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", str(HERE / "validate.py"),
                               "--preview-worker"], env=env, capture_output=True,
                              text=True, encoding="utf8")
        if proc.returncode != 0:
            raise RuntimeError(f"preview 子进程失败 exit={proc.returncode}\n{proc.stderr[-2000:]}")
        worker_out = json.loads(proc.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    baseline = json.loads((HERE / "baseline-preview.json").read_text(encoding="utf8"))["rows"]
    cases = json.loads((HERE.parent / "dev-cases.json").read_text(encoding="utf8"))
    case_ids = [c["id"] for c in cases]

    action_diffs, context_diffs, missing = [], [], []
    for pid in OTHER:
        for cid in case_ids:
            b_turns = baseline[pid][cid]
            w_turns = worker_out["rows"][pid][cid]
            for i, (b, w) in enumerate(zip(b_turns, w_turns)):
                for k in CTX_KEYS:
                    if b[k] != w[k]:
                        action_diffs.append({"pid": pid, "case": cid, "turn": i + 1,
                                             "field": k, "baseline": b[k], "candidate": w[k]})
                if b["context"] != w["context"]:
                    bl, wl = b["context"].splitlines(), w["context"].splitlines()
                    removed = [x for x in bl if x not in wl]
                    added = [x for x in wl if x not in bl]
                    context_diffs.append({"pid": pid, "case": cid, "turn": i + 1,
                                          "removed": removed, "added": added})
                # 缺失字段：listen 轮应含 first_attention 或 emotion_reading 注入
                if w["behavior"] == "listen" and w["move"] not in ("quiet",):
                    ctx = w["context"]
                    if "留意" not in ctx and "按这个角度回应" not in ctx:
                        missing.append({"pid": pid, "case": cid, "turn": i + 1,
                                        "issue": "listen 轮未注入 first_attention/emotion_reading"})
                if w["behavior"] == "celebrate" and "庆祝用户明确说出的进展" not in w["context"]:
                    missing.append({"pid": pid, "case": cid, "turn": i + 1,
                                    "issue": "celebrate 轮缺少公共庆祝约束"})

    # 仍然相似：候选 move 序列聚类（权重未改，预期与基线一致）
    sig_groups = defaultdict(list)
    for pid in OTHER:
        sig = " | ".join("/".join(str(t["move"]) for t in worker_out["rows"][pid][cid])
                         for cid in case_ids)
        sig_groups[sig].append(pid)
    still_similar = [pids for pids in sig_groups.values() if len(pids) > 1]

    # first_attention 跨 30 张唯一性
    fa = defaultdict(list)
    for pid, c in merged.items():
        fa[c.cognition.first_attention].append(pid)
    fa_dup = {k: v for k, v in fa.items() if len(v) > 1}

    result = {
        "type": "round5_taskB_validation",
        "in_memory": {"validate_all_ok": rep.ok, "count": rep.count,
                      "examples_total": rep.examples_total,
                      "errors": rep.errors, "warnings": rep.warnings,
                      "per_card_schema": per_card},
        "invariance": invariance,
        "invariance_all_ok": all(x["all_ok"] for x in invariance),
        "worker_validate_all_ok": worker_out["ok"],
        "worker_count": worker_out["count"],
        "worker_errors": worker_out["errors"],
        "preview_comparison": {
            "action_permission_diffs": action_diffs,
            "context_diff_count": len(context_diffs),
            "context_diffs": context_diffs,
            "missing_fields": missing,
            "still_similar_move_groups": still_similar,
            "first_attention_duplicates": fa_dup,
        },
        "reproduce": [
            "backend\\.venv\\Scripts\\python.exe -X utf8 -B docs\\teleagent-round5\\probe.py  # 基线（只读）",
            "backend\\.venv\\Scripts\\python.exe -X utf8 -B docs\\teleagent-round5\\B\\validate.py  # 本验证",
        ],
    }
    (HERE / "validation-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8")

    print("=== 内存校验 ===")
    print(f"validate_all ok={rep.ok} count={rep.count} examples={rep.examples_total}")
    print(f"errors={rep.errors}")
    print(f"warnings={rep.warnings}")
    print(f"invariance_all_ok={result['invariance_all_ok']}")
    bad = [x for x in invariance if not x["all_ok"]]
    if bad:
        print("不变性失败:", bad)
    print("=== 子进程 preview 对比 ===")
    print(f"worker validate_all ok={worker_out['ok']} count={worker_out['count']}")
    print(f"动作/权限差异数={len(action_diffs)}")
    if action_diffs:
        print(json.dumps(action_diffs, ensure_ascii=False, indent=2))
    print(f"context 修改轮数={len(context_diffs)}")
    print(f"缺失字段={missing}")
    print(f"仍然相似的 move 组={still_similar}")
    print(f"first_attention 重复={fa_dup}")
    print("written:", HERE / "validation-result.json")
    if not (rep.ok and result["invariance_all_ok"] and worker_out["ok"]
            and not action_diffs and not missing and not fa_dup):
        print("RESULT: FAIL")
        sys.exit(1)
    print("RESULT: PASS")


if __name__ == "__main__":
    if "--preview-worker" in sys.argv:
        worker()
    else:
        parent()