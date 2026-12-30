"""Round 10 synthetic pack checks. Reuses the public round 9 adversarial fixtures."""
from __future__ import annotations
import csv
import tempfile
import traceback
from forms import make_forms
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
PACK_PATH = ROOT / "docs" / "teleagent-round6" / "C" / "pack.py"
R6_PUBLIC = ROOT / "docs" / "teleagent-round6" / "C"
PRIVATE = HERE / "private"
RUNS = HERE / "runs"
sys.dont_write_bytecode = True

EXPECTED_PERSONAS = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]
MODEL = "offline-placeholder"
TEMPERATURE = 0.0
LABEL_A, LABEL_B = "verA", "verB"
DATA_KIND = "synthetic_placeholder_not_model_result"
SEED = 20261230
SYNTH_MARKER = ".synthetic_placeholder_only"

checks: list[dict] = []
detail: dict = {"data_kind": DATA_KIND, "failures": [], "notes": []}


def check(name: str, ok: bool, public_detail: str = "", private_detail: object = None):
    checks.append({"name": name, "ok": bool(ok)})

    if not ok:
        detail["failures"].append({"name": name, "detail": private_detail})


def load_pack():
    spec = importlib.util.spec_from_file_location("r6_pack_readonly", PACK_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.HERE = HERE  # 运行时边界适配：输出根重定向到本轮 C/，工具文件未修改
    return module


def placeholder_reply(serial: int) -> str:
    return (f"〔虚构占位〕第十轮离线校验第{serial:03d}号占位回复，"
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


def ngrams(text: str, n: int) -> set[str]:
    return {text[i:i + n] for i in range(len(text) - n + 1)}


def main() -> int:
    pack = load_pack()
    RUNS.mkdir(exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="synthetic_", dir=RUNS))
    (base / SYNTH_MARKER).write_text(DATA_KIND, encoding="utf8")
    detail["run"] = base.name
    # ---------- 1. 题面合同 ----------
    full_spec, spec = pack.load_spec(PRIVATE / "holdout.json", None)
    check("角色网格为指定六人", spec["personas"] == EXPECTED_PERSONAS,
          f"personas={len(spec['personas'])}")
    check("场景数为 4 且各恰好三轮", len(spec["cases"]) == 4
          and all(len(c["turns"]) == 3 for c in spec["cases"]),
          f"cases={len(spec['cases'])}, turns={sum(len(c['turns']) for c in spec['cases'])}")
    notes = json.loads((PRIVATE/"holdout_notes.json").read_text("utf8"))["cases"]
    fields = ("facts", "subject", "boundary", "angles", "errors", "uncertain")
    check("逐轮评分依据完整", len(notes) == 4 and all(
        case["id"] == note["id"] and len(note["turns"]) == 3 and all(
            t["turn"] == i and all(t.get(k) for k in fields)
            and isinstance(t["angles"], list) and len(t["angles"]) >= 2
            for i, t in enumerate(note["turns"],1))
        for case, note in zip(spec["cases"],notes)))
    redactor = pack.Redactor(HERE / "redactions.json", [MODEL, LABEL_A, LABEL_B])
    check("题面无身份泄漏", all(redactor.scan(t["text"]) is None
          for c in spec["cases"] for t in c["turns"]))
    check("公开资源一致", all(pack.sha256_file(HERE/name)==pack.sha256_file(R6_PUBLIC/name)
          for name in ("index.html","redactions.json")))
    # ---------- 5. 完整打包链路 ----------
    inputs = base / "inputs"
    inputs.mkdir()
    rows_a = build_rows(pack, spec, LABEL_A, 1)
    rows_b = build_rows(pack, spec, LABEL_B, 73)
    pack.write_jsonl(inputs / "a.jsonl", rows_a)
    pack.write_jsonl(inputs / "b.jsonl", rows_b)
    check("占位回复生成 2 版 × 72 条", len(rows_a) == 72 and len(rows_b) == 72,
          f"a={len(rows_a)}, b={len(rows_b)}")

    out = base / "package"
    prepared = pack.build_package(
        spec_path=PRIVATE / "holdout.json", a_path=inputs / "a.jsonl", b_path=inputs / "b.jsonl",
        label_a=LABEL_A, label_b=LABEL_B, model=MODEL, temperature=TEMPERATURE,
        out=out, seed=SEED, redactions_path=HERE / "redactions.json", data_kind=DATA_KIND)
    (out / SYNTH_MARKER).write_text("synthetic placeholder package\n", encoding="utf-8")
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

    sid_a = {r["session_id"] for r in rows_a}
    sid_b = {r["session_id"] for r in rows_b}
    session_ok = len(sid_a) == 24 and len(sid_b) == 24 and not (sid_a & sid_b)
    check("会话独立（两版各 24 会话且不相交）", session_ok,
          f"a={len(sid_a)}, b={len(sid_b)}, overlap={len(sid_a & sid_b)}")

    case_by_id = {c["id"]: c for c in spec["cases"]}
    mat_by_id = {m["item_id"]: m for m in material}
    text_problems = []
    for item in answers["items"]:
        case = case_by_id[item["case_id"]]
        mat = mat_by_id[item["item_id"]]
        for i, t in enumerate(mat["turns"]):
            if t["user_text"] != case["turns"][i]["text"]:
                text_problems.append({"item": item["item_id"], "turn": i + 1})
    check("用户原话在匿名材料中逐字不改", not text_problems,
          f"turns_checked={len(answers['items']) * 3}", text_problems)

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
        mat = mat_by_id[item["item_id"]]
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
    file_hash_ok = (pack.sha256_text((out / "stage1.jsonl").read_text(encoding="utf-8"))
                    == answers["stage1_sha256"]
                    and pack.sha256_text((out / "stage2.json").read_text(encoding="utf-8"))
                    == answers["stage2_sha256"])
    check("包文件指纹与私有映射一致（换行归一）", file_hash_ok)
    check("评审 UI 与说明随包产出", (out / "index.html").exists()
          and (out / "INSTRUCTIONS.txt").exists())

    unit_lookup = {u["unit_id"]:u for u in stage2["units"]}
    check("单侧内容对账",len(unit_lookup)==48 and all(
        unit_lookup[u["unit_id"]]["turns"] == [
            {"turn": t["turn"], "user_text": t["user_text"], "reply": t[u["side"]+"_reply"]}
            for t in mat_by_id[u["item_id"]]["turns"]] for u in answers["units"]))
    forms = make_forms(out, answers, SEED)
    sizes = {"preference":24, "identity":48, "horizontal":144}
    for pool in ("ai","human"):
        for phase, count in sizes.items():
            with (forms/f"{pool}_{phase}.csv").open(encoding="utf-8-sig",newline="") as handle:
                rows = list(csv.DictReader(handle))
            check(pool+" "+phase, len(rows)==count and all(not r["issue" if phase!="identity" else "confidence"] for r in rows))
            if phase=="horizontal":
                groups = {}
                lookup = {u["unit_id"]:u for u in answers["units"]}
                for r in rows:
                    unit = lookup[r["unit_id"]]
                    groups.setdefault(r["group"],[]).append((unit["case_id"],unit["version"],r["turn"],unit["persona_id"]))
                check(pool+" 横向组对齐",len(groups)==24 and all(
                    len(g)==6 and len(set(x[:3] for x in g))==1 and set(x[3] for x in g)==set(EXPECTED_PERSONAS)
                    for g in groups.values()))
    # ---------- 6. 角色自称脱敏正向样例 ----------
    redact_terms = json.loads((HERE / "redactions.json").read_text(encoding="utf-8"))["terms"]
    inject_term = redact_terms[0]  # 动态取脱敏词表首项，不在公开代码硬编码身份
    mini_spec = {"personas": ["nuan"], "cases": [spec["cases"][0]]}
    mini_path = base / "redact_spec.json"
    pack.dump_json(mini_path, mini_spec)
    redact_rows = build_rows(pack, mini_spec, LABEL_A, 1)
    redact_rows[0]["reply"] = f"{inject_term}陪着你呢，这事咱们慢慢说。"
    redact_rows_b = build_rows(pack, mini_spec, LABEL_B, 73)
    ra, rb = base / "redact_a.jsonl", base / "redact_b.jsonl"
    pack.write_jsonl(ra, redact_rows)
    pack.write_jsonl(rb, redact_rows_b)
    redact_out = base / "redact_package"
    redact_prepared = pack.build_package(
        spec_path=mini_path, a_path=ra, b_path=rb, label_a=LABEL_A, label_b=LABEL_B,
        model=MODEL, temperature=TEMPERATURE, out=redact_out, seed=SEED,
        redactions_path=HERE / "redactions.json", data_kind=DATA_KIND)
    (redact_out / SYNTH_MARKER).write_text("synthetic\n", encoding="utf-8")
    r_item = redact_prepared["answers"]["items"][0]
    r_mat = redact_prepared["material_rows"][0]
    r_side = next(s for s in ("left", "right") if r_item["sides"][s] == LABEL_A)
    side_info = r_item["turns"][0][r_side]
    anon_text = r_mat["turns"][0][f"{r_side}_reply"]
    redact_ok = (side_info["redaction_count"] > 0
                 and "[已隐去]" in anon_text
                 and redactor.scan(anon_text) is None
                 and side_info["source_sha256"] != side_info["anonymous_sha256"])
    check("角色自称被脱敏且匿名正文不残留标识", redact_ok,
          f"redaction_count={side_info['redaction_count']}",
          {"anon": anon_text} if not redact_ok else None)

    # ---------- 7. 负向样例（须被现有工具拒绝） ----------
    case0 = spec["cases"][0]
    neg_spec = {"personas": EXPECTED_PERSONAS, "cases": [case0]}
    neg_spec_path = base / "neg_spec.json"
    pack.dump_json(neg_spec_path, neg_spec)
    base_rows = build_rows(pack, neg_spec, LABEL_A, 1)

    def rejected(name: str, fn):
        try:
            fn()
        except (ValueError, FileExistsError) as exc:
            check(name, True, "已按预期拒绝")
            detail["notes"].append({"negative": name, "rejected": True,
                                    "reason_type": type(exc).__name__})
            return
        check(name, False, "未被拒绝", {"negative": name})

    def duplicate():
        rows = [dict(r) for r in base_rows] + [dict(base_rows[0])]
        p = base / "neg_duplicate.jsonl"
        pack.write_jsonl(p, rows)
        pack.validate_records(p, LABEL_A, neg_spec, MODEL, TEMPERATURE, {case0["id"]})

    def tampered():
        rows = [dict(r) for r in base_rows]
        rows[0]["user_text"] = rows[0]["user_text"] + "（篡改）"
        p = base / "neg_tampered.jsonl"
        pack.write_jsonl(p, rows)
        pack.validate_records(p, LABEL_A, neg_spec, MODEL, TEMPERATURE, {case0["id"]})

    def history_crosswire():
        # 历史串线：第二轮的历史用户消息换成了另一场景的原话
        other_text = spec["cases"][1]["turns"][0]["text"]
        rows = [dict(r) for r in base_rows]
        rows[1]["history_before"] = [{"role": "user", "content": other_text}]
        p = base / "neg_crosswire.jsonl"
        pack.write_jsonl(p, rows)
        pack.validate_records(p, LABEL_A, neg_spec, MODEL, TEMPERATURE, {case0["id"]})

    def bad_history():
        rows = [dict(r) for r in base_rows]
        rows[0]["history_before"] = [{"role": "user", "content": "凭空多出的历史"}]
        p = base / "neg_history.jsonl"
        pack.write_jsonl(p, rows)
        pack.validate_records(p, LABEL_A, neg_spec, MODEL, TEMPERATURE, {case0["id"]})

    def session_reuse():
        rows = [dict(r) for r in base_rows]
        rows[3]["session_id"] = rows[0]["session_id"]
        p = base / "neg_session.jsonl"
        pack.write_jsonl(p, rows)
        pack.validate_records(p, LABEL_A, neg_spec, MODEL, TEMPERATURE, {case0["id"]})

    def identity_leak():
        bad_spec = json.loads(json.dumps(neg_spec, ensure_ascii=False))
        bad_spec["cases"][0]["turns"][0]["text"] += inject_term + "你觉得呢"
        p = base / "neg_identity_spec.json"
        pack.dump_json(p, bad_spec)
        rows = build_rows(pack, bad_spec, LABEL_A, 1)
        pa, pb = base / "neg_identity_a.jsonl", base / "neg_identity_b.jsonl"
        pack.write_jsonl(pa, rows)
        pack.write_jsonl(pb, build_rows(pack, bad_spec, LABEL_B, 73))
        pack.build_package(spec_path=p, a_path=pa, b_path=pb, label_a=LABEL_A, label_b=LABEL_B,
                           model=MODEL, temperature=TEMPERATURE, out=base / "neg_identity_pkg",
                           seed=SEED, redactions_path=HERE / "redactions.json", data_kind=DATA_KIND)

    def cross_version_session():
        rows_b = build_rows(pack, neg_spec, LABEL_B, 73)
        for r in rows_b:
            r["session_id"] = r["session_id"].replace(LABEL_B, LABEL_A)
        pa, pb = base / "neg_overlap_a.jsonl", base / "neg_overlap_b.jsonl"
        pack.write_jsonl(pa, base_rows)
        pack.write_jsonl(pb, rows_b)
        pack.build_package(spec_path=neg_spec_path, a_path=pa, b_path=pb, label_a=LABEL_A,
                           label_b=LABEL_B, model=MODEL, temperature=TEMPERATURE,
                           out=base / "neg_overlap_pkg", seed=SEED,
                           redactions_path=HERE / "redactions.json", data_kind=DATA_KIND)

    rejected("负向：重复记录被拒绝", duplicate)
    rejected("负向：篡改用户原话被拒绝", tampered)
    rejected("负向：历史串线（跨场景历史）被拒绝", history_crosswire)
    rejected("负向：首轮非空历史被拒绝", bad_history)
    rejected("负向：会话跨角色场景复用被拒绝", session_reuse)
    rejected("负向：原话含身份词被拒绝", identity_leak)
    rejected("负向：两版会话复用被拒绝", cross_version_session)

    # ---------- 8. 缺行不静默（工具合同：占位呈现 + 报告不完整） ----------
    miss_rows_a = [dict(r) for r in base_rows[1:]]  # 抽掉第一条记录
    miss_rows_b = build_rows(pack, neg_spec, LABEL_B, 73)
    ma, mb = base / "neg_missing_a.jsonl", base / "neg_missing_b.jsonl"
    pack.write_jsonl(ma, miss_rows_a)
    pack.write_jsonl(mb, miss_rows_b)
    miss_out = base / "missing_package"
    miss_prepared = pack.build_package(
        spec_path=neg_spec_path, a_path=ma, b_path=mb, label_a=LABEL_A, label_b=LABEL_B,
        model=MODEL, temperature=TEMPERATURE, out=miss_out, seed=SEED,
        redactions_path=HERE / "redactions.json", data_kind=DATA_KIND)
    (miss_out / SYNTH_MARKER).write_text("synthetic\n", encoding="utf-8")
    mc = miss_prepared["collection"]
    miss_placeholders = sum(
        1 for m in miss_prepared["material_rows"] for t in m["turns"]
        for side in ("left", "right") if t[f"{side}_reply"] == pack.MISSING_ABSENT)
    miss_events = [e for e in mc["events"] if e["kind"] == "missing"]
    miss_ok = (mc["complete"] is False and mc["missing_count"] == 1
               and miss_placeholders == 1 and len(miss_events) == 1
               and len(miss_prepared["answers"]["affected_item_ids"]) == 1)
    check("缺行不静默：占位呈现且采集报告标记不完整", miss_ok,
          f"missing={mc['missing_count']}, placeholders={miss_placeholders}, complete={mc['complete']}",
          None if miss_ok else {"events": miss_events})

    # ---------- 9. 公开材料不泄漏题面/编号，.gitignore 生效 ----------
    user_6grams = set().union(*(ngrams(t["text"], 6)
                                for c in spec["cases"] for t in c["turns"]))
    case_ids = [c["id"] for c in spec["cases"]]
    public_files = [HERE / "README.md", HERE / "REVIEW_PROTOCOL.md", HERE / "check.py", HERE / "forms.py", HERE / "index.html", HERE / "redactions.json"]
    public_problems = []
    for pf in public_files:
        if not pf.exists():
            public_problems.append({"file": pf.name, "missing": True})
            continue
        txt = pf.read_text(encoding="utf-8")
        hit_grams = sorted(g for g in user_6grams if g in txt)
        hit_ids = [cid for cid in case_ids if cid in txt]
        if hit_grams or hit_ids:
            public_problems.append({"file": pf.name, "grams": len(hit_grams), "ids": hit_ids})
    check("公开文档与工具代码无题面与场景编号泄漏", not public_problems,
          f"files={len(public_files)}", public_problems)

    gi = HERE / ".gitignore"
    gi_txt = gi.read_text(encoding="utf-8") if gi.exists() else ""
    check(".gitignore 忽略 private/、runs/ 与 __pycache__/",
          "private/" in gi_txt and "runs/" in gi_txt and "__pycache__/" in gi_txt)

    # ---------- 汇总 ----------
    failed = [c for c in checks if not c["ok"]]
    detail["summary"] = {
        "checks_total": len(checks), "checks_passed": len(checks) - len(failed),
        "personas": len(spec["personas"]), "cases": len(spec["cases"]),
        "user_turns": sum(len(c["turns"]) for c in spec["cases"]),
        "stage1_pairs": len(material), "stage2_units": len(stage2["units"]),
        "placeholder_replies": hash_total, "hash_matched": hash_ok,
        "negative_tests": 7, "missing_row_behavior_test": 1,
    }
    (PRIVATE / "check_detail.json").write_text(
        json.dumps(detail, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("checks",len(checks),"passed",len(checks)-len(failed),"failed",len(failed))
    return int(bool(failed))


if __name__ == "__main__":
    if not all((PRIVATE/name).is_file() for name in ("holdout.json","holdout_notes.json")):
        raise SystemExit("Missing local private inputs. See C/README.md.")
    try:
        sys.exit(main())
    except Exception:
        (PRIVATE/"check_error.txt").write_text(traceback.format_exc(), encoding="utf8")
        raise SystemExit("Synthetic check failed. See local private log.")
