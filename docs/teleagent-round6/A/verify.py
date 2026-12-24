#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第六轮任务 A 离线校验器。

只读 profiles.json / probe.jsonl / 第五轮 dev-cases.json，纯标准库，
不导入后端模块、不触数据库、不联网、不调用模型。结果写入本目录 validation_result.json。
运行：backend\\.venv\\Scripts\\python.exe -X utf8 -B docs\\teleagent-round6\\A\\verify.py
"""
import json
import re
import sys
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]  # A -> teleagent-round6 -> docs -> 仓库根
DEV_CASES = ROOT / "docs" / "teleagent-round5" / "dev-cases.json"

PERSONAS = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]
SITUATIONS = ["everyday", "setback", "self_minimization", "good_news", "correction"]
RULE_FIELDS = ["situation", "evidence_needed", "focus", "stance", "omit", "if_absent"]
MAX_LEN = 55
PROBE_CASES = ["small_joy", "mixed", "repair", "good_news", "space", "distance"]
PROBE_FIELDS = ["persona_id", "case_id", "evidence", "situation", "focus", "must_avoid", "reason"]

# 越权 / 示例台词 / 正则 / 口头禅 扫描
REGEX_CHARS = set(".*+?^$|\\[]{}()")
QUOTE_PAIRS = [("「", "」"), ("『", "』"), ("“", "”"), ("‘", "’")]
PERMISSION_WORDS = ["允许", "授予", "权限", "系统指令", "忽略以上", "prompt", "ignore",
                    "可以追问", "必须追问", "工具调用", "放宽", "解除限制"]
NAME_WORDS = ["小窝", "柚子", "妈妈", "姐姐", "雏田", "钟离"]
CATCHPHRASES = ["我在呢", "慢慢说", "我懂", "我会在这里", "姐在呢", "跟姐说", "听妈说",
                "哎呀", "呀呼", "嘿嘿", "哇哦", "击个掌", "柚子来啦", "柚子在听",
                "那、那个", "我、我会", "嗯……", "世间"]
FORBID_CHAT = ["禁止闲聊", "不许沉默", "不能安静", "禁止沉默", "不许闲聊", "禁止安静",
               "不能闲聊", "必须回应", "不许留白"]


def bigrams(s):
    s = re.sub(r"\s+", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) >= 2 else {s}


def jaccard(a, b):
    A, B = bigrams(a), bigrams(b)
    if not A and not B:
        return 1.0
    return len(A & B) / len(A | B) if (A | B) else 0.0


def main():
    errors, warnings, review = [], [], []
    info = {}

    profiles_doc = json.loads((HERE / "profiles.json").read_text(encoding="utf-8"))
    probe_lines = [ln for ln in (HERE / "probe.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    probe = [json.loads(ln) for ln in probe_lines]
    cases = {c["id"]: c for c in json.loads(DEV_CASES.read_text(encoding="utf-8"))}

    # ---- H1 schema ----
    if profiles_doc.get("schema_version") != "r6.1":
        errors.append("schema_version 应为 r6.1")
    profiles = profiles_doc.get("profiles", {})
    if set(profiles) != set(PERSONAS):
        errors.append(f"profiles 键应恰为六角色，实际 {sorted(profiles)}")

    all_rules = []          # (persona, rule)
    combo_seen = {}         # (focus,stance,omit) -> list of (persona,situation)
    pair_seen = set()
    field_lens = []
    for pid in PERSONAS:
        p = profiles.get(pid, {})
        for k in ("default_lens", "avoid", "rules"):
            if k not in p:
                errors.append(f"{pid} 缺字段 {k}")
        if not isinstance(p.get("default_lens"), str) or not p["default_lens"].strip():
            errors.append(f"{pid}.default_lens 应为非空字符串")
        if not isinstance(p.get("avoid"), str) or not p["avoid"].strip():
            errors.append(f"{pid}.avoid 应为非空字符串")
        rules = p.get("rules", [])
        if not isinstance(rules, list) or len(rules) != 5:
            errors.append(f"{pid}.rules 应恰为 5 条，实际 {len(rules) if isinstance(rules, list) else '非数组'}")
            continue
        sits = [r.get("situation") for r in rules]
        if sorted(sits) != sorted(SITUATIONS):
            errors.append(f"{pid} 五种情况覆盖不全或重复：{sits}")
        for r in rules:
            sit = r.get("situation")
            if (pid, sit) in pair_seen:
                errors.append(f"(persona,situation) 重复：{pid}/{sit}")
            pair_seen.add((pid, sit))
            if set(r) != set(RULE_FIELDS):
                errors.append(f"{pid}/{sit} 字段应恰为六个，实际 {sorted(r)}")
            for f in RULE_FIELDS:
                v = r.get(f, "")
                if not isinstance(v, str) or not v.strip():
                    errors.append(f"{pid}/{sit}.{f} 应为非空字符串")
                    continue
                L = len(v)
                field_lens.append((pid, sit, f, L))
                if L > MAX_LEN:
                    errors.append(f"{pid}/{sit}.{f} 超 {MAX_LEN} 字（{L}）：{v}")
            combo = (r.get("focus"), r.get("stance"), r.get("omit"))
            combo_seen.setdefault(combo, []).append((pid, sit))
            all_rules.append((pid, r))

    # ---- H9 组合唯一性 ----
    for combo, owners in combo_seen.items():
        if len(owners) > 1:
            errors.append(f"focus+stance+omit 组合重复：{owners}")

    # ---- H11 缺省行为 / H12 越权扫描 ----
    def scan_text(pid, sit, field, text):
        hits = []
        if any(ch in REGEX_CHARS for ch in text):
            hits.append("含正则元字符")
        for a, b in QUOTE_PAIRS:
            if a in text and b in text:
                inner = text.split(a, 1)[1].split(b, 1)[0]
                if len(inner) >= 6:
                    hits.append("疑似示例台词引号")
                    break
        for w in PERMISSION_WORDS:
            if w in text:
                hits.append(f"越权词:{w}")
        for w in NAME_WORDS:
            if w in text:
                hits.append(f"角色名:{w}")
        for w in CATCHPHRASES:
            if w in text:
                hits.append(f"口头禅:{w}")
        for w in FORBID_CHAT:
            if w in text:
                hits.append(f"禁止闲聊/沉默:{w}")
        if hits:
            errors.append(f"{pid}/{sit}.{field} {'; '.join(hits)}：{text}")

    for pid in PERSONAS:
        p = profiles.get(pid, {})
        scan_text(pid, "-", "default_lens", p.get("default_lens", ""))
        scan_text(pid, "-", "avoid", p.get("avoid", ""))
        for r in p.get("rules", []):
            for f in RULE_FIELDS:
                if f != "situation":
                    scan_text(pid, r.get("situation"), f, r.get(f, ""))
        # 每个角色至少一条 if_absent 收敛到普通闲聊/安静/接受原话
        conv = [r.get("if_absent", "") for r in p.get("rules", [])]
        if not any(("闲聊" in c or "安静" in c or "接受原话" in c or "按原话" in c) for c in conv):
            warnings.append(f"{pid} 的 if_absent 未显式收敛到闲聊/安静/接受原话，请人工确认")

    # ---- H13 纠正后事实优先 ----
    for pid, r in all_rules:
        if r.get("situation") == "correction":
            blob = r.get("focus", "") + r.get("stance", "")
            if not ("纠正" in blob or "新事实" in blob):
                errors.append(f"{pid}/correction 未体现纠正后事实优先")

    # ---- H10 probe ----
    if len(probe) != 36:
        errors.append(f"probe 应 36 行，实际 {len(probe)}")
    expect_pairs = {(pid, cid) for pid in PERSONAS for cid in PROBE_CASES}
    got_pairs = set()
    for row in probe:
        if set(row) != set(PROBE_FIELDS):
            errors.append(f"probe 字段不符：{sorted(row)}")
            continue
        pid, cid = row["persona_id"], row["case_id"]
        got_pairs.add((pid, cid))
        if pid not in PERSONAS:
            errors.append(f"probe 非法 persona {pid}")
        if cid not in cases:
            errors.append(f"probe 非法 case {cid}")
            continue
        ev = row["evidence"]
        if not isinstance(ev, str) or not ev.strip():
            errors.append(f"{pid}/{cid} evidence 空")
        elif not any(ev in t for t in cases[cid]["turns"]):
            errors.append(f"{pid}/{cid} evidence 非该场景用户原文连续片段：{ev}")
        sit = row["situation"]
        if sit is not None and sit not in SITUATIONS:
            errors.append(f"{pid}/{cid} situation 非法：{sit}")
        if cid == "space":
            if sit is not None:
                errors.append(f"{pid}/space situation 应为 null")
            if row["focus"] != "":
                errors.append(f"{pid}/space 安静结束 focus 应留空")
        if not isinstance(row["must_avoid"], str) or not row["must_avoid"].strip():
            errors.append(f"{pid}/{cid} must_avoid 空")
        if not isinstance(row["reason"], str) or not row["reason"].strip():
            errors.append(f"{pid}/{cid} reason 空")
    if got_pairs != expect_pairs:
        errors.append(f"probe 未覆盖 6x6：缺 {sorted(expect_pairs - got_pairs)} 多 {sorted(got_pairs - expect_pairs)}")

    # ---- S1 跨角色雷同（人工复核，不声称辨识度）----
    by_sit = {s: [(pid, r) for pid, r in all_rules if r.get("situation") == s] for s in SITUATIONS}
    similarity_hits = []
    for s, rows in by_sit.items():
        for (pa, ra), (pb, rb) in combinations(rows, 2):
            sims = {f: round(jaccard(ra.get(f, ""), rb.get(f, "")), 3) for f in ("focus", "stance", "omit")}
            if max(sims.values()) >= 0.5:
                similarity_hits.append({"situation": s, "pair": [pa, pb], "jaccard": sims})
    similarity_hits.sort(key=lambda x: -max(x["jaccard"].values()))
    for h in similarity_hits:
        review.append(f"[人工复核] {h['situation']} {h['pair'][0]}×{h['pair'][1]} 字面重合 {h['jaccard']}")

    # ---- S3 三组对照：同一事实由不同角色选择 ----
    def probe_focus(pid, cid):
        for row in probe:
            if row["persona_id"] == pid and row["case_id"] == cid:
                return row["focus"]
        return ""
    contrasts = []
    for cid, group in [("mixed", ["nuan", "hinata", "sister"]),
                       ("good_news", ["yui", "sister", "zhongli"]),
                       ("repair", ["nuan", "yui", "zhongli"])]:
        ev = next((r["evidence"] for r in probe if r["case_id"] == cid), "")
        contrasts.append({
            "case_id": cid, "shared_evidence": ev,
            "choices": [{"persona_id": pid, "focus": probe_focus(pid, cid)} for pid in group],
        })

    # ---- S4 一条规则实际字符数 ----
    sample = next((r for pid, r in all_rules if pid == "nuan" and r.get("situation") == "setback"), None)
    sample_chars = {}
    if sample:
        sample_chars = {f: len(sample[f]) for f in RULE_FIELDS}
        sample_chars["total"] = sum(sample_chars[f] for f in RULE_FIELDS)

    # ---- 汇总 ----
    max_len = max((L for _, _, _, L in field_lens), default=0)
    info = {
        "rules_total": len(all_rules),
        "field_count": len(field_lens),
        "max_field_len": max_len,
        "max_len_limit": MAX_LEN,
        "default_lens_lens": {pid: len(profiles.get(pid, {}).get("default_lens", "")) for pid in PERSONAS},
        "avoid_lens": {pid: len(profiles.get(pid, {}).get("avoid", "")) for pid in PERSONAS},
        "probe_rows": len(probe),
        "similarity_review_count": len(similarity_hits),
        "sample_rule_chars": sample_chars,
        "three_contrasts": contrasts,
        "similarity_review": similarity_hits,
    }
    result = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "manual_review": review,
        "info": info,
    }
    (HERE / "validation_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 60)
    print(f"规则总数 {len(all_rules)}（应 30）  probe 行数 {len(probe)}（应 36）")
    print(f"字段最长 {max_len} 字（上限 {MAX_LEN}）")
    if sample_chars:
        print("示例规则 nuan/setback 各字段字符数：", sample_chars)
    print("-" * 60)
    print("三组对照（同一事实，不同角色关注点）：")
    for c in contrasts:
        print(f"  [{c['case_id']}] 共用证据：{c['shared_evidence']}")
        for ch in c["choices"]:
            print(f"    {ch['persona_id']}: {ch['focus']}")
    print("-" * 60)
    if similarity_hits:
        print(f"跨角色字面重合 >=0.5 共 {len(similarity_hits)} 项（仅人工复核，不据此声称辨识度）：")
        for h in similarity_hits[:12]:
            print(f"  {h['situation']} {h['pair'][0]}×{h['pair'][1]} {h['jaccard']}")
    else:
        print("跨角色字面重合均 <0.5。")
    print("-" * 60)
    if warnings:
        print("警告：")
        for w in warnings:
            print("  " + w)
    if errors:
        print(f"错误 {len(errors)} 项：")
        for e in errors:
            print("  " + e)
    print("=" * 60)
    print("总结：", "PASS" if not errors else "FAIL")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())