# -*- coding: utf-8 -*-
"""任务 B 内部分析脚本：汇总 probe 基线与 v3 卡关键运行时字段。只读源数据。"""
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.dont_write_bytecode = True

OTHER = "anime danheng furina ganyu hutao kakashi klee march7 nahida naruto nezuko paimon raiden sakura succubus venti xiaomei".split()
PILOT = "nuan yui mama sister hinata zhongli".split()

baseline = json.loads((HERE / "baseline-preview.json").read_text(encoding="utf8"))
rows = baseline["rows"]
cases = json.loads((HERE.parent / "dev-cases.json").read_text(encoding="utf8"))
case_ids = [c["id"] for c in cases]

out = []
out.append("=== 一、17 角色 move 序列（9 案例 × 2 轮）===")
sig_groups = defaultdict(list)
for pid in OTHER + PILOT:
    seq = []
    for cid in case_ids:
        seq.append("/".join(str(r["move"]) for r in rows[pid][cid]))
    sig = " | ".join(seq)
    sig_groups[sig].append(pid)
    out.append(f"\n[{pid}]")
    for cid, s in zip(case_ids, seq):
        out.append(f"  {cid:10s} {s}")
out.append("\n=== 二、move 序列完全相同的分组（含试点对照）===")
for sig, pids in sig_groups.items():
    if len(pids) > 1:
        out.append(f"同序列组: {pids}")
        out.append(f"  {sig}")

out.append("\n=== 三、behavior/subject/question/advice 差异点 ===")
for cid in case_ids:
    nturn = len(rows[OTHER[0]][cid])
    for i in range(nturn):
        combos = defaultdict(list)
        for pid in OTHER + PILOT:
            r = rows[pid][cid][i]
            key = (r["behavior"], r["subject"], r["question"], r["advice"], r["stage"])
            combos[key].append(pid)
        out.append(f"\n{cid} 轮{i+1}:")
        for key, pids in combos.items():
            out.append(f"  {key} -> {len(pids)}人 {pids if len(pids)<=8 else str(len(pids))+'人'}")

out.append("\n=== 四、mixed 案例轮1 的 context（emotion_reading 注入对比）===")
for pid in OTHER:
    ctx = rows[pid]["mixed"][0]["context"]
    out.append(f"\n[{pid}]\n{ctx}")

out.append("\n=== 五、small_joy 案例轮1 的 context（first_attention 注入对比）===")
for pid in OTHER:
    ctx = rows[pid]["small_joy"][0]["context"]
    out.append(f"\n[{pid}]\n{ctx}")

out.append("\n=== 六、good_news 案例轮1 的 context（user_good_news 注入对比）===")
for pid in OTHER:
    ctx = rows[pid]["good_news"][0]["context"]
    out.append(f"\n[{pid}]\n{ctx}")

(HERE / "baseline-summary.txt").write_text("\n".join(out), encoding="utf8")

# ---- v3 卡 digest ----
import os
os.environ.update(LLM_ENABLED="false", DEBUG="true", DATABASE_URL="",
                  DIALOG_POLICY_ENABLED="true", DIALOG_POLICY_PERSONAS="*",
                  ROLE_CARDS_ENABLED="true", DIALOGUE_ENGINE_V3="true")
from app.services.personality_engine import load_all
from app import personas

cards = load_all()
d = []
for pid in OTHER + PILOT:
    c = cards[pid]
    p = personas.get(pid)
    d.append(f"\n######## {pid} · {c.identity.name} ########")
    d.append(f"positioning: {c.identity.positioning}")
    d.append(f"core_values: {c.personality.core_values}")
    d.append(f"inner_conflict: {c.personality.inner_conflict}")
    d.append(f"weak_spots: {c.personality.weak_spots}")
    d.append(f"traits: {c.traits.model_dump(exclude={'notes'})}")
    d.append(f"weights: {c.behavior_preferences.model_dump(exclude={'notes'})}")
    d.append("cognition:")
    for k, v in c.cognition.model_dump().items():
        d.append(f"  {k}: {v}")
    d.append("communication:")
    for k, v in c.communication.model_dump().items():
        d.append(f"  {k}: {v}")
    d.append("emotion_expression:")
    for k, v in c.emotion_expression.model_dump().items():
        d.append(f"  {k}: {v}")
    d.append("relationship:")
    for k, v in c.relationship.model_dump().items():
        d.append(f"  {k}: {v}")
    d.append(f"interests: {c.world_knowledge.interests}")
    d.append(f"life_details: {c.world_knowledge.life_details}")
    d.append(f"md.rhythm: {p['rhythm']}")
    d.append(f"md.speech: {p['speech']}")
    d.append(f"md.cares: {p['cares']}")
    d.append("dialogue_examples:")
    for e in c.dialogue_examples:
        d.append(f"  [{e.id}] situation={e.situation} behavior={e.behavior} intent={e.intent}")
        for t in e.turns:
            d.append(f"    {t.role}: {t.content}")
    d.append(f"design_notes: {c.design_notes}")
(HERE / "card-digest.txt").write_text("\n".join(d), encoding="utf8")
print("written:", HERE / "baseline-summary.txt", HERE / "card-digest.txt")
print("digest bytes:", (HERE / "card-digest.txt").stat().st_size)