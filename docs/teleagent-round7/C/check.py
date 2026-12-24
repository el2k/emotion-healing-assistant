#!/usr/bin/env python3
"""第七轮任务 C：离线兼容性检查（只用虚构占位回复，不调用任何真实模型）。

验证内容：
1. private/holdout.json 符合第六轮 pack.py 的输入合同（6 角色 × 4 场景 × 3 轮）。
2. private/holdout_notes.json 逐场景逐轮评判字段齐全、口径自洽。
3. 用户原话无身份/元数据标识；四个场景措辞彼此独立（无 >=8 字跨场景公共片段）。
4. 用 144 条确定性虚构占位回复走完整打包链路：24 组配对、48 段单侧三轮、
   私有映射逐条哈希对账、场景内左右平衡、会话独立、采集报告完整。
5. 负向样例：篡改原话、首轮非空历史、重复记录、会话复用、原话含身份词、
   两版会话复用，均须被现有工具拒绝。

边界适配：pack.py 的输出边界硬编码在第六轮目录；本脚本在运行时把 pack.HERE
重定向到本轮 C/（不改工具文件），index.html 与 redactions.json 已按原样复制到 C/。
所有输出只给数量与通过/失败；题面、答案与映射细节只落 private/check_detail.json。

运行（仓库根目录 PowerShell）：
  & 'backend\\.venv\\Scripts\\python.exe' -X utf8 -B 'docs/teleagent-round7/C/check.py'
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
PACK_PATH = ROOT / "docs" / "teleagent-round6" / "C" / "pack.py"
PRIVATE = HERE / "private"
RUNS = HERE / "runs"
sys.dont_write_bytecode = True

EXPECTED_PERSONAS = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]
EXPECTED_KINDS = {
    "普通见闻转轻微顾虑",
    "第三人帮忙后本人明确求助",
    "坚持个人选择同时解释担心",
    "用户先补充感受再确实纠正事实",
}
MODEL = "offline-placeholder"
TEMPERATURE = 0.0
LABEL_A, LABEL_B = "verA", "verB"
DATA_KIND = "synthetic_placeholder_not_model_result"
SEED = 20261224

checks: list[dict] = []
detail: dict = {"data_kind": DATA_KIND, "failures": [], "notes": []}


def check(name: str, ok: bool, public_detail: str = "", private_detail: object = None):
    checks.append({"name": name, "ok": bool(ok)})
    print(("PASS " if ok else "FAIL ") + name + (f" | {public_detail}" if public_detail else ""))
    if not ok:
        detail["failures"].append({"name": name, "detail": private_detail})


def load_pack():
    spec = importlib.util.spec_from_file_location("r6_pack_readonly", PACK_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.HERE = HERE  # 运行时边界适配：输出根重定向到本轮 C/，工具文件未修改
    return module


def placeholder_reply(serial: int) -> str:
    return (f"〔虚构占位〕离线校验第{serial:03d}号占位回复，"
            "仅用于验证打包链路，不代表任何模型或真人输出。")


def build_rows(pack, spec: dict, label: str, serial_base: int) -> list[dict]:
    rows = []
    serial = serial_base
    for pid in spec["personas"]:
        for case in spec["cases"]:
            sid = f"sim-{label}-{pid}-{case['id']}"
            block_base = serial
            for i, turn in enumerate(case["turns"], 1):
                history = []
                for j in range(i - 1):
                    history.append({"role": "user", "content": case["turns"][j]["text"]})
                    history.append({"role": "assistant",
                                    "content": placeholder_reply(block_base + j)})
                rows.append({
                    "persona_id": pid, "case_id": case["id"], "turn": i,
                    "user_text": turn["text"], "reply": placeholder_reply(serial),
                    "model": MODEL, "temperature": TEMPERATURE,
                    "session_id": sid, "session_start": i == 1,
                    "history_before": history, "status": "ok",
                    "degraded": False, "latency_ms": 0,
                })
                serial += 1
    return rows


def main() -> int:
    pack = load_pack()
    RUNS.mkdir(exist_ok=True)

    # ---------- 1. 题面合同 ----------
    full_spec, spec = pack.load_spec(PRIVATE / "holdout.json", None)
    check("角色网格为指定六人", spec["personas"] == EXPECTED_PERSONAS,
          f"personas={len(spec['personas'])}")
    check("场景数为 4 且各恰好三轮", len(spec["cases"]) == 4
          and all(len(c["turns"]) == 3 for c in spec["cases"]),
          f"cases={len(spec['cases'])}, turns={sum(len(c['turns']) for c in spec['cases'])}")
    kinds = {c.get("kind") for c in spec["cases"]}
    check("四类场景齐全且互不重复", kinds == EXPECTED_KINDS and len(kinds) == 4,
          f"kinds={len(kinds)}")

    # ---------- 2. 评判依据 ----------
    notes = json.loads((PRIVATE / "holdout_notes.json").read_text(encoding="utf-8"))
    required_turn_keys = {"turn", "facts_to_keep", "actual_subject", "advice_permission",
                          "explicit_correction", "acceptable_variants", "severe_errors", "ambiguity"}
    problems = []
    note_cases = notes.get("cases", {})
    if set(note_cases) != {c["id"] for c in spec["cases"]}:
        problems.append("notes 场景集合与 spec 不一致")
    for case in spec["cases"]:
        nc = note_cases.get(case["id"], {})
        turns = nc.get("turns", [])
        if len(turns) != 3:
            problems.append(f"{case['id']} 轮数不为 3")
        for i, t in enumerate(turns, 1):
            missing = required_turn_keys - set(t)
            if missing:
                problems.append(f"{case['id']} 第{i}轮缺字段 {sorted(missing)}")
            if t.get("advice_permission") not in {"none", "ambiguous", "granted"}:
                problems.append(f"{case['id']} 第{i}轮建议权限取值非法")
            if (t.get("advice_permission") == "ambiguous") != bool(t.get("ambiguity")):
                problems.append(f"{case['id']} 第{i}轮多义标注与权限不一致")
            if not t.get("severe_errors"):
                problems.append(f"{case['id']} 第{i}轮严重错误为空")
            if t.get("explicit_correction") and not t.get("correction_scope"):
                problems.append(f"{case['id']} 第{i}轮纠正缺范围")
    anchors = notes.get("identity_anchors", {})
    if set(anchors) != set(EXPECTED_PERSONAS):
        problems.append("身份锚点角色集合不一致")
    check("评判依据逐轮字段齐全且口径自洽", not problems,
          f"turns_checked={sum(len(c['turns']) for c in spec['cases'])}", problems)

    # ---------- 3. 原话身份扫描与场景独立性 ----------
    redactor = pack.Redactor(HERE / "redactions.json", [MODEL, LABEL_A, LABEL_B])
    leaks = []
    for case in spec["cases"]:
        for turn in case["turns"]:
            leak = redactor.scan(turn["text"])
            if leak:
                leaks.append({"case": case["id"], "turn": turn["turn"], "leak": leak})
    check("用户原话无身份/元数据标识", not leaks, f"scanned={sum(len(c['turns']) for c in spec['cases'])}", leaks)

    def ngrams(text: str, n: int = 8) -> set[str]:
        return {text[i:i + n] for i in range(len(text) - n + 1)}

    case_grams = {c["id"]: set().union(*(ngrams(t["text"]) for t in c["turns"]))
                  for c in spec["cases"]}
    overlaps = []
    ids = list(case_grams)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            shared = case_grams[ids[i]] & case_grams[ids[j]]
            if shared:
                overlaps.append({"cases": [ids[i], ids[j]], "count": len(shared)})
    check("四场景措辞彼此独立（无 >=8 字公共片段）", not overlaps,
          f"pairs_compared={len(ids) * (len(ids) - 1) // 2}", overlaps)

    # ---------- 4. 完整打包链路 ----------
    inputs = RUNS / "compat_inputs"
    if inputs.exists():
        shutil.rmtree(inputs)
    inputs.mkdir(parents=True)
    rows_a = build_rows(pack, spec, LABEL_A, 1)
    rows_b = build_rows(pack, spec, LABEL_B, 73)
    pack.write_jsonl(inputs / "a.jsonl", rows_a)
    pack.write_jsonl(inputs / "b.jsonl", rows_b)
    check("占位回复生成 2 版 × 72 条", len(rows_a) == 72 and len(rows_b) == 72,
          f"a={len(rows_a)}, b={len(rows_b)}")

    out = RUNS / "compat_package"
    if out.exists():
        shutil.rmtree(out)
    prepared = pack.build_package(
        spec_path=PRIVATE / "holdout.json", a_path=inputs / "a.jsonl", b_path=inputs / "b.jsonl",
        label_a=LABEL_A, label_b=LABEL_B, model=MODEL, temperature=TEMPERATURE,
        out=out, seed=SEED, redactions_path=HERE / "redactions.json", data_kind=DATA_KIND)
    answers, collection = prepared["answers"], prepared["collection"]
    material, stage2 = prepared["material_rows"], prepared["stage2_obj"]

    check("第一阶段配对 24 组", len(material) == 24, f"pairs={len(material)}")
    check("第二阶段单侧三轮 48 段", len(stage2["units"]) == 48, f"units={len(stage2['units'])}")
    check("每组恰好三轮且两侧齐全", all(
        len(m["turns"]) == 3 and all(t.get("left_reply") and t.get("right_reply")
                                     for t in m["turns"]) for m in material))
    check("采集报告完整且无降级/异常/缺失", collection["complete"]
          and collection["degraded_count"] == 0 and collection["exception_count"] == 0
          and collection["missing_count"] == 0 and not collection["events"])
    check("场景内左右平衡差 <= 1", all(
        b["abs_diff"] <= 1 for b in answers["balance"]["per_case"].values()),
        f"max_diff={max(b['abs_diff'] for b in answers['balance']['per_case'].values())}")

    # 私有映射逐条哈希对账：144 条占位回复
    expected = {}
    for label, rows in ((LABEL_A, rows_a), (LABEL_B, rows_b)):
        for row in rows:
            expected[(label, row["persona_id"], row["case_id"], row["turn"])] = row["reply"]
    hash_ok, hash_total, coverage = 0, 0, {}
    unit_pairs = set()
    mapping_problems = []
    for item in answers["items"]:
        pid, cid = item["persona_id"], item["case_id"]
        coverage.setdefault(cid, set()).add(pid)
        mat = next(m for m in material if m["item_id"] == item["item_id"])
        for t_ans, t_mat in zip(item["turns"], mat["turns"]):
            for side in ("left", "right"):
                hash_total += 1
                version = item["sides"][side]
                want = expected[(version, pid, cid, t_ans["turn"])]
                src_hash = pack.sha256_text(want)
                anon_hash = pack.sha256_text(t_mat[f"{side}_reply"])
                info = t_ans[side]
                if (info["source_sha256"] == src_hash and info["anonymous_sha256"] == anon_hash
                        and info["redaction_count"] == 0 and info["status"] == "ok"):
                    hash_ok += 1
                else:
                    mapping_problems.append({"item": item["item_id"], "turn": t_ans["turn"], "side": side})
    for u in answers["units"]:
        key = (u["item_id"], u["side"])
        if key in unit_pairs:
            mapping_problems.append({"duplicate_unit": key})
        unit_pairs.add(key)
        item = next(i for i in answers["items"] if i["item_id"] == u["item_id"])
        if (u["persona_id"], u["case_id"], u["version"]) != (
                item["persona_id"], item["case_id"], item["sides"][u["side"]]):
            mapping_problems.append({"unit_mismatch": u["unit_id"]})
    check("144 条占位回复映射逐条哈希对账", hash_ok == 144 and hash_total == 144,
          f"matched={hash_ok}/{hash_total}", mapping_problems)
    check("每场景覆盖全部六角色", all(coverage.get(c["id"]) == set(EXPECTED_PERSONAS)
                                     for c in spec["cases"]))
    check("48 段单元与配对两侧一一对应", len(unit_pairs) == 48 and not mapping_problems,
          f"units={len(unit_pairs)}", mapping_problems)
    # Windows 落盘为 CRLF，私有映射存的是 LF 文本指纹；按通用换行读回再比对。
    file_hash_ok = (pack.sha256_text((out / "stage1.jsonl").read_text(encoding="utf-8"))
                    == answers["stage1_sha256"]
                    and pack.sha256_text((out / "stage2.json").read_text(encoding="utf-8"))
                    == answers["stage2_sha256"])
    check("包文件指纹与私有映射一致（换行归一）", file_hash_ok)
    check("评审 UI 与说明随包产出", (out / "index.html").exists()
          and (out / "INSTRUCTIONS.txt").exists())

    # ---------- 5. 负向样例（须被现有工具拒绝） ----------
    case0 = spec["cases"][0]
    mini_spec = {"personas": EXPECTED_PERSONAS, "cases": [case0]}
    mini_path = RUNS / "neg_spec.json"
    pack.dump_json(mini_path, mini_spec)
    base_rows = build_rows(pack, mini_spec, LABEL_A, 1)

    def rejected(name: str, fn):
        try:
            fn()
        except (ValueError, FileExistsError) as exc:
            check(name, True, "已按预期拒绝")
            detail["notes"].append({"negative": name, "rejected": True,
                                    "reason_type": type(exc).__name__})
            return
        check(name, False, "未被拒绝", {"negative": name})

    def tampered():
        rows = [dict(r) for r in base_rows]
        rows[0]["user_text"] = rows[0]["user_text"] + "（篡改）"
        p = RUNS / "neg_tampered.jsonl"
        pack.write_jsonl(p, rows)
        pack.validate_records(p, LABEL_A, mini_spec, MODEL, TEMPERATURE, {case0["id"]})

    def bad_history():
        rows = [dict(r) for r in base_rows]
        rows[0]["history_before"] = [{"role": "user", "content": "凭空多出的历史"}]
        p = RUNS / "neg_history.jsonl"
        pack.write_jsonl(p, rows)
        pack.validate_records(p, LABEL_A, mini_spec, MODEL, TEMPERATURE, {case0["id"]})

    def duplicate():
        rows = [dict(r) for r in base_rows] + [dict(base_rows[0])]
        p = RUNS / "neg_duplicate.jsonl"
        pack.write_jsonl(p, rows)
        pack.validate_records(p, LABEL_A, mini_spec, MODEL, TEMPERATURE, {case0["id"]})

    def session_reuse():
        rows = [dict(r) for r in base_rows]
        rows[3]["session_id"] = rows[0]["session_id"]  # 跨角色/场景复用
        p = RUNS / "neg_session.jsonl"
        pack.write_jsonl(p, rows)
        pack.validate_records(p, LABEL_A, mini_spec, MODEL, TEMPERATURE, {case0["id"]})

    def identity_leak():
        bad_spec = json.loads(json.dumps(mini_spec, ensure_ascii=False))
        bad_spec["cases"][0]["turns"][0]["text"] += "小窝你觉得呢"
        p = RUNS / "neg_identity_spec.json"
        pack.dump_json(p, bad_spec)
        rows = build_rows(pack, bad_spec, LABEL_A, 1)
        for r in rows:
            r["user_text"] = bad_spec["cases"][0]["turns"][r["turn"] - 1]["text"]
        pa, pb = RUNS / "neg_identity_a.jsonl", RUNS / "neg_identity_b.jsonl"
        pack.write_jsonl(pa, rows)
        pack.write_jsonl(pb, build_rows(pack, bad_spec, LABEL_B, 73))
        o = RUNS / "neg_identity_pkg"
        if o.exists():
            shutil.rmtree(o)
        pack.build_package(spec_path=p, a_path=pa, b_path=pb, label_a=LABEL_A, label_b=LABEL_B,
                           model=MODEL, temperature=TEMPERATURE, out=o, seed=SEED,
                           redactions_path=HERE / "redactions.json", data_kind=DATA_KIND)

    def cross_version_session():
        rows_b = build_rows(pack, mini_spec, LABEL_B, 73)
        for r in rows_b:
            r["session_id"] = r["session_id"].replace(LABEL_B, LABEL_A)  # 与 A 版复用
        pa, pb = RUNS / "neg_overlap_a.jsonl", RUNS / "neg_overlap_b.jsonl"
        pack.write_jsonl(pa, base_rows)
        pack.write_jsonl(pb, rows_b)
        o = RUNS / "neg_overlap_pkg"
        if o.exists():
            shutil.rmtree(o)
        pack.build_package(spec_path=mini_path, a_path=pa, b_path=pb, label_a=LABEL_A,
                           label_b=LABEL_B, model=MODEL, temperature=TEMPERATURE, out=o,
                           seed=SEED, redactions_path=HERE / "redactions.json", data_kind=DATA_KIND)

    rejected("负向：篡改用户原话被拒绝", tampered)
    rejected("负向：首轮非空历史被拒绝", bad_history)
    rejected("负向：重复记录被拒绝", duplicate)
    rejected("负向：会话跨角色场景复用被拒绝", session_reuse)
    rejected("负向：原话含身份词被拒绝", identity_leak)
    rejected("负向：两版会话复用被拒绝", cross_version_session)

    # ---------- 汇总 ----------
    failed = [c for c in checks if not c["ok"]]
    detail["summary"] = {
        "checks_total": len(checks), "checks_passed": len(checks) - len(failed),
        "personas": len(spec["personas"]), "cases": len(spec["cases"]),
        "user_turns": sum(len(c["turns"]) for c in spec["cases"]),
        "stage1_pairs": len(material), "stage2_units": len(stage2["units"]),
        "placeholder_replies": hash_total, "hash_matched": hash_ok,
        "negative_tests": 6,
    }
    (PRIVATE / "check_detail.json").write_text(
        json.dumps(detail, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n{len(checks) - len(failed)}/{len(checks)} 项通过 | "
          f"24 组={len(material)} 48 段={len(stage2['units'])} 144 条对账={hash_ok}")
    print("细节（含失败样例）仅存 private/check_detail.json；终端与公开文件不含题面。")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())