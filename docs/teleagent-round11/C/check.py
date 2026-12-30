"""第十一轮 C 组占位验证：复用第六轮公开打包合同与第十轮公开检查思路。

性质声明：本脚本只生成离线虚构占位回复，用于验证打包与评审材料链路。
不是模型实测，不是真人评分，不得据此推断任何版本偏好或角色辨识度。
所有占位数据写入 runs/ 下新建带标记目录；失败原文只进 private/ 本地日志。
"""
from __future__ import annotations
import csv
import importlib.util
import json
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

from forms import (HORIZONTAL_FIELDS, FLAG_FIELDS, NA, make_forms,
                   normalize_flag, validate_horizontal_row)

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
NOTE_FIELDS = ("facts", "subject", "boundary", "angles", "errors", "uncertain")
GW_FIELDS = ("request", "recipient", "kept_facts", "to_confirm")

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
    module.HERE = HERE  # 仅本进程内把输出根重定向到本轮 C/，公开工具文件不修改
    return module


def placeholder_reply(serial: int) -> str:
    return (f"〔虚构占位〕第十一轮离线校验第{serial:03d}号占位回复，"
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


def git_ignored(paths: list[str]) -> bool:
    try:
        proc = subprocess.run(["git", "check-ignore", "-v", *paths], cwd=str(ROOT),
                              capture_output=True, text=True, encoding="utf-8")
    except OSError:
        return False
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    return proc.returncode == 0 and len(lines) == len(paths)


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
    notes = json.loads((PRIVATE / "holdout_notes.json").read_text("utf8"))["cases"]
    check("逐轮评分依据完整", len(notes) == 4 and all(
        case["id"] == note["id"] and len(note["turns"]) == 3 and all(
            t["turn"] == i and all(t.get(k) for k in NOTE_FIELDS)
            and isinstance(t["angles"], list) and len(t["angles"]) >= 2
            for i, t in enumerate(note["turns"], 1))
        for case, note in zip(spec["cases"], notes)))
    redactor = pack.Redactor(HERE / "redactions.json", [MODEL, LABEL_A, LABEL_B])
    check("题面无身份泄漏", all(redactor.scan(t["text"]) is None
          for c in spec["cases"] for t in c["turns"]))
    check("公开资源与第六轮一致", all(pack.sha256_file(HERE / name) == pack.sha256_file(R6_PUBLIC / name)
          for name in ("index.html", "redactions.json")))

    # ---------- 2. 四组题面结构与两道代写题的逐轮区分 ----------
    by_kind = {}
    for note in notes:
        by_kind.setdefault(note.get("kind"), []).append(note)
    check("四组生活领域与请求类型齐备",
          len(by_kind.get("personal_decision", [])) == 1
          and len(by_kind.get("memory_share", [])) == 1
          and len(by_kind.get("ghostwriting", [])) == 2)
    decision = by_kind.get("personal_decision", [{}])[0]
    d_turns = decision.get("turns", [])
    check("决定题：前两轮可观察细节、末轮才给真实理由",
          len(d_turns) == 3 and d_turns[0].get("observable_details") is True
          and d_turns[1].get("observable_details") is True
          and d_turns[2].get("real_reason_disclosed") is True)
    memory = by_kind.get("memory_share", [{}])[0]
    m_turns = memory.get("turns", [])
    check("往事题：区分他人与自己感受、末轮只想说说",
          len(m_turns) == 3 and m_turns[1].get("other_vs_self_separated") is True
          and m_turns[2].get("advice_declined") is True)
    gw = by_kind.get("ghostwriting", [])
    check("两道代写题逐轮区分请求/收件人/保留事实/待确认",
          len(gw) == 2 and all(len(n["turns"]) == 3 and all(
              all(t.get(k) for k in GW_FIELDS) for t in n["turns"]) for n in gw))
    forms_used = {n["turns"][1].get("request_form") for n in gw}
    check("两题代写形式不同且第二轮为明确请求",
          len(forms_used) == 2 and all(n["turns"][1].get("request_form") for n in gw))
    corrections = [t["correction"] for n in gw for t in n["turns"]
                   if isinstance(t.get("correction"), dict)]
    check("中途只更正一个事实并保留另一个",
          len(corrections) == 1 and all(corrections[0].get(k) for k in ("corrected", "retained"))
          and corrections[0]["corrected"] != corrections[0]["retained"])
    check("一题结尾向收件人核实未确认条件",
          sum(1 for n in gw if n["turns"][2].get("confirm_with_recipient") is True
              and n["turns"][2].get("to_confirm")) == 1)
    check("另一题先保留不确定、再明确代写、最后缩小承诺",
          sum(1 for n in gw if n["turns"][0].get("uncertainty_retained") is True
              and n["turns"][1].get("explicit_request") is True
              and n["turns"][2].get("scope_narrowed") is True) == 1)

    # ---------- 3. 忽略规则真实生效 ----------
    gi = HERE / ".gitignore"
    gi_txt = gi.read_text(encoding="utf-8") if gi.exists() else ""
    check(".gitignore 忽略 private/、runs/ 与 __pycache__/",
          "private/" in gi_txt and "runs/" in gi_txt and "__pycache__/" in gi_txt)
    rel = [(PRIVATE / "holdout.json").relative_to(ROOT).as_posix(),
           (RUNS / "test").relative_to(ROOT).as_posix()]
    check("git check-ignore 确认题库与运行目录被忽略", git_ignored(rel),
          f"paths={len(rel)}")

    # ---------- 4. 完整打包链路 ----------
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
    unit_lookup = {u["unit_id"]: u for u in stage2["units"]}
    check("单侧内容对账", len(unit_lookup) == 48 and all(
        unit_lookup[u["unit_id"]]["turns"] == [
            {"turn": t["turn"], "user_text": t["user_text"], "reply": t[u["side"] + "_reply"]}
            for t in mat_by_id[u["item_id"]]["turns"]] for u in answers["units"]))

    # ---------- 5. 两阶段锁定保留 + 第三阶段横向表（AI 与真人分开） ----------
    ui_txt = (HERE / "index.html").read_text(encoding="utf-8")
    check("网页保留两阶段锁定与阶段二门禁", all(k in ui_txt for k in (
        "lockStage1Btn", "lockStage2Btn", "handleStage2File", "state.stage1Locked")))
    check("网页不含第三阶段，横向表由协调人发放", "horizontal" not in ui_txt.lower())
    forms = make_forms(out, answers, SEED)
    sizes = {"preference": 24, "identity": 48, "horizontal": 144}
    for pool in ("ai", "human"):
        for phase, count in sizes.items():
            with (forms / f"{pool}_{phase}.csv").open(encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                header = list(reader.fieldnames or [])
                rows = list(reader)
            blank_key = "confidence" if phase == "identity" else "issue"
            check(pool + " " + phase, len(rows) == count and all(not r[blank_key] for r in rows))
            if phase == "horizontal":
                check(pool + " 横向表增列齐全", header == HORIZONTAL_FIELDS,
                      f"columns={len(header)}")
                check(pool + " 横向表增列初始为空", all(
                    not r[k] for r in rows for k in FLAG_FIELDS))
                groups = {}
                lookup = {u["unit_id"]: u for u in answers["units"]}
                for r in rows:
                    unit = lookup[r["unit_id"]]
                    groups.setdefault(r["group"], []).append(
                        (unit["case_id"], unit["version"], r["turn"], unit["persona_id"]))
                check(pool + " 横向组对齐", len(groups) == 24 and all(
                    len(g) == 6 and len(set(x[:3] for x in g)) == 1
                    and set(x[3] for x in g) == set(EXPECTED_PERSONAS)
                    for g in groups.values()))
    check("AI 与真人各三张独立空表", len(list(forms.glob("*.csv"))) == 6)

    flag_ok, flag_problems = True, []
    for raw, want in (("是", "是"), ("否", "否"), ("不适用", NA), ("NA", NA),
                      ("n/a", NA), ("yes", "是"), ("no", "否"), ("", ""), ("   ", "")):
        try:
            got = normalize_flag(raw)
        except ValueError:
            got = "raised"
        if got != want:
            flag_ok = False
            flag_problems.append({"positive_case": True})
    for raw in ("也许", "部分", "2", "unknown"):
        try:
            normalize_flag(raw)
            flag_ok = False
            flag_problems.append({"negative_not_rejected": True})
        except ValueError:
            pass
    check("横向判定列允许不适用且非法取值被拒", flag_ok, "", flag_problems)
    sample = {k: "" for k in HORIZONTAL_FIELDS}
    sample.update({"group": "G01", "unit_id": "placeholder-unit", "turn": "1"})
    row_ok = validate_horizontal_row(sample) is True
    for mutate in ("drop_column", "bad_flag", "empty_id"):
        bad = dict(sample)
        if mutate == "drop_column":
            del bad["boundary_ok"]
        elif mutate == "bad_flag":
            bad["recipient_ok"] = "大概"
        else:
            bad["unit_id"] = ""
        try:
            validate_horizontal_row(bad)
            row_ok = False
        except ValueError:
            pass
    check("横向表行校验：缺列/非法值/空编号被拒", row_ok)

    # ---------- 6. 角色自称脱敏正向样例 ----------
    redact_terms = json.loads((HERE / "redactions.json").read_text(encoding="utf-8"))["terms"]
    inject_term = redact_terms[0]  # 动态取词表首项，不在公开代码硬编码身份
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

    # ---------- 8. 缺行不静默 ----------
    miss_rows_a = [dict(r) for r in base_rows[1:]]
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

    # ---------- 9. 公开材料不泄漏题面/编号 ----------
    user_6grams = set().union(*(ngrams(t["text"], 6)
                                for c in spec["cases"] for t in c["turns"]))
    case_ids = [c["id"] for c in spec["cases"]]
    public_files = [HERE / name for name in (
        "README.md", "REVIEW_PROTOCOL.md", "check.py", "forms.py", "index.html", "redactions.json")]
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

    # ---------- 汇总 ----------
    failed = [c for c in checks if not c["ok"]]
    detail["summary"] = {
        "checks_total": len(checks), "checks_passed": len(checks) - len(failed),
        "personas": len(spec["personas"]), "cases": len(spec["cases"]),
        "user_turns": sum(len(c["turns"]) for c in spec["cases"]),
        "stage1_pairs": len(material), "stage2_units": len(stage2["units"]),
        "placeholder_replies": hash_total, "hash_matched": hash_ok,
        "horizontal_columns": len(HORIZONTAL_FIELDS),
        "negative_tests": 7, "missing_row_behavior_test": 1,
        "nature": "synthetic placeholder verification, not model output and not human scoring",
    }
    (PRIVATE / "check_detail.json").write_text(
        json.dumps(detail, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("checks", len(checks), "passed", len(checks) - len(failed), "failed", len(failed))
    return int(bool(failed))


if __name__ == "__main__":
    if not all((PRIVATE / name).is_file() for name in ("holdout.json", "holdout_notes.json")):
        raise SystemExit("Missing local private inputs. See C/README.md.")
    try:
        sys.exit(main())
    except Exception:
        (PRIVATE / "check_error.txt").write_text(traceback.format_exc(), encoding="utf8")
        raise SystemExit("Synthetic check failed. See local private log.")
