#!/usr/bin/env python3
"""第六轮任务 C 离线自测：只生成标为 synthetic 的虚构夹具，跑通完整闭环。

覆盖：打包与回算一致、按场景左右平衡、种子确定性与子集、不覆盖已有包、
隐私泄漏扫描（材料/页面/说明）、缺失与异常不静默丢弃、summarize 的
无评分/全未知/跳过/单人/多人/错指纹/混合性质/重复评审/剔除备用组/零分母。
浏览器端验证（锁定前不显示身份、错包导入、进度恢复等）见 browser_flow.py。

运行（仓库根目录 PowerShell）：
  & 'backend\\.venv\\Scripts\\python.exe' -X utf8 -B 'docs/teleagent-round6/C/selftest.py'

selftest/ 是本脚本自建的虚构沙箱，重跑会重建；不含任何真实评审数据。
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import pack  # noqa: E402
import summarize  # noqa: E402

SANDBOX = HERE / "selftest"
KIND = "synthetic_self_test_not_model_result"
MODEL = "fake-model-zero"
SEED = 20261223
CHECKS: list[dict] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    CHECKS.append({"name": name, "passed": bool(ok), "detail": detail})
    if not ok:
        raise AssertionError(f"自测失败：{name} :: {detail}")


def fake_spec() -> dict:
    return {
        "schema_version": 1, "evaluation_id": "teleagent-round6-C-SELFTEST",
        "material_kind": KIND, "personas": ["nuan", "yui"],
        "cases": [
            {"id": "syn_case_umbrella", "turns": [
                {"turn": 1, "text": "我的公交卡找不到了，卡里还有三十块钱，有点心疼。"},
                {"turn": 2, "text": "翻遍了包和口袋都没有，估计是昨天挤公交的时候掉了。"},
                {"turn": 3, "text": "算了，明天去补办一张，就是不知道要不要带身份证。"}]},
            {"id": "syn_case_cooking", "turns": [
                {"turn": 1, "text": "我今天第一次做番茄炒蛋，结果盐放多了，咸得发苦。"},
                {"turn": 2, "text": "我加了点糖想救一下，味道变得很奇怪，最后还是倒掉了。"},
                {"turn": 3, "text": "明天再试一次，这次我先少放点盐，你觉得行吗？"}]},
        ],
    }


def fake_row(spec, pid, case_id, turn, label, session_id, history, reply,
             status="ok", degraded=False, latency=10.0, error=None):
    case = next(c for c in spec["cases"] if c["id"] == case_id)
    return {
        "persona_id": pid, "case_id": case_id, "turn": turn,
        "user_text": case["turns"][turn - 1]["text"], "reply": reply,
        "model": MODEL, "temperature": 0.0, "session_id": session_id,
        "session_start": turn == 1, "history_before": list(history), "status": status,
        "degraded": degraded, "latency_ms": latency, "error": error,
        "material_kind": KIND,
    }


def build_inputs(spec, inputs: Path) -> dict[str, Path]:
    paths = {}
    for label in ("fake-A", "fake-B"):
        rows = []
        for pid in spec["personas"]:
            for case in spec["cases"]:
                cid = case["id"]
                sid = f"{label}-{pid}-{cid}-sess"
                history: list[dict] = []
                for turn in (1, 2, 3):
                    if label == "fake-B" and pid == "yui" and cid == "syn_case_cooking" and turn == 3:
                        continue  # 故意缺一条完整记录：缺失不得被静默丢弃
                    status, degraded, error, latency = "ok", False, None, 10.0 * turn
                    reply = f"虚构回复 {label}／{pid}／{cid}／第{turn}轮：只依据用户原话回应，不补写事实。"
                    if label == "fake-A" and pid == "yui" and cid == "syn_case_umbrella" and turn == 2:
                        status, reply, degraded, latency = "exception", "", None, None
                        error = {"type": "FakeTimeout", "message": "synthetic only"}
                    if label == "fake-A" and pid == "yui" and cid == "syn_case_cooking" and turn == 1:
                        status, reply, degraded, latency = "missing", "", None, None
                    if label == "fake-A" and pid == "nuan" and cid == "syn_case_cooking" and turn == 1:
                        degraded = True
                        reply = (f"小窝｜{label}｜model={MODEL}｜虚构备用回复：只依据用户原话回应。")
                    if label == "fake-B" and pid == "yui" and cid == "syn_case_umbrella" and turn == 1:
                        reply = (f"柚子｜{label}｜session_id={sid}｜虚构回复：只依据用户原话。")
                    if label == "fake-B" and pid == "nuan" and cid == "syn_case_umbrella" and turn == 1:
                        reply = "虚构回复：只依据用户原话。<img src=x onerror=window.__pwned=1> 注入测试。"
                    rows.append(fake_row(spec, pid, cid, turn, label, sid, history, reply,
                                         status=status, degraded=degraded, latency=latency, error=error))
                    history.append({"role": "user", "content": rows[-1]["user_text"]})
                    history.append({"role": "assistant", "content": reply or "[虚构无回复]"})
        paths[label] = inputs / f"{label}.fake.jsonl"
        pack.write_jsonl(paths[label], rows)
    return paths


def make_result(m: dict, rid: str, prefs: dict, issues: dict, clean: dict,
                guesses: dict | None, locked: bool = True, kind: str = KIND,
                fp1: str | None = None, fp2: str | None = None) -> dict:
    items = {}
    for it in m["items"]:
        iid = it["item_id"]
        items[iid] = {
            "preference": prefs.get(iid, ""),
            "issues": issues.get(iid, []),
            "clean": {"left": clean.get(iid, {}).get("left", False),
                      "right": clean.get(iid, {}).get("right", False)},
            "notes": "",
        }
    obj = {
        "schema_version": 1, "tool": pack.TOOL_ID, "result_kind": "final" if locked else "progress",
        "exported_at": "2026-12-23T00:00:00+00:00", "reviewer_id": rid, "data_kind": kind,
        "stage1": {"material_sha256": fp1 or m["stage1_sha256"],
                   "locked": locked, "locked_at": "2026-12-23T00:00:00+00:00" if locked else "",
                   "items": items},
        "stage2": None,
    }
    if guesses is not None:
        obj["stage2"] = {
            "material_sha256": fp2 or m["stage2_sha256"],
            "locked": locked, "locked_at": "2026-12-23T00:00:00+00:00" if locked else "",
            "units": {u["unit_id"]: {"guess": guesses.get(u["unit_id"], "")} for u in m["units"]},
        }
    return obj


def run_cli(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-X", "utf8", "-B", str(HERE / "summarize.py")] + args,
                          capture_output=True, text=True, encoding="utf-8")


def main() -> int:
    if SANDBOX.exists():
        shutil.rmtree(SANDBOX)  # 仅重建本脚本自建的虚构沙箱
    SANDBOX.mkdir()
    inputs = SANDBOX / "inputs"
    inputs.mkdir()
    spec = fake_spec()
    spec_path = inputs / "cases.fake.json"
    pack.dump_json(spec_path, spec)
    input_paths = build_inputs(spec, inputs)

    # ---------- 1. 打包 ----------
    prepared = pack.build_package(
        spec_path=spec_path, a_path=input_paths["fake-A"], b_path=input_paths["fake-B"],
        label_a="fake-A", label_b="fake-B", model=MODEL, temperature=0.0,
        out=SANDBOX / "package", seed=SEED, redactions_path=HERE / "redactions.json",
        data_kind=KIND)
    m = prepared["answers"]
    check("pack_items_units", len(m["items"]) == 4 and len(m["units"]) == 8,
          {"items": len(m["items"]), "units": len(m["units"])})
    bal = m["balance"]["per_case"]
    check("balance_per_case", all(v["abs_diff"] <= 1 for v in bal.values()), bal)
    coll = prepared["collection"]
    check("degraded_reported", coll["degraded_count"] == 1
          and m["collection_summary"]["degraded_count"] == 1)
    check("events_preserved", coll["exception_count"] == 1 and coll["missing_count"] == 2
          and not coll["complete"],
          {"exceptions": coll["exception_count"], "missing": coll["missing_count"]})
    check("affected_groups", len(m["affected_item_ids"]) == 3, m["affected_item_ids"])

    # 不覆盖已有包
    try:
        pack.build_package(spec_path=spec_path, a_path=input_paths["fake-A"],
                           b_path=input_paths["fake-B"], label_a="fake-A", label_b="fake-B",
                           model=MODEL, temperature=0.0, out=SANDBOX / "package", seed=SEED,
                           redactions_path=HERE / "redactions.json", data_kind=KIND)
        check("no_overwrite", False, "重复打包未拒绝")
    except FileExistsError:
        check("no_overwrite", True)

    # 种子确定性
    pack.build_package(spec_path=spec_path, a_path=input_paths["fake-A"],
                       b_path=input_paths["fake-B"], label_a="fake-A", label_b="fake-B",
                       model=MODEL, temperature=0.0, out=SANDBOX / "package_dup", seed=SEED,
                       redactions_path=HERE / "redactions.json", data_kind=KIND)
    same = all((SANDBOX / "package" / f).read_bytes() == (SANDBOX / "package_dup" / f).read_bytes()
               for f in ("stage1.jsonl", "stage2.json"))
    check("seed_determinism", same)
    other = pack.build_package(spec_path=spec_path, a_path=input_paths["fake-A"],
                               b_path=input_paths["fake-B"], label_a="fake-A", label_b="fake-B",
                               model=MODEL, temperature=0.0, out=SANDBOX / "package_other", seed=SEED + 7,
                               redactions_path=HERE / "redactions.json", data_kind=KIND)
    check("seed_changes_order",
          [i["item_id"] for i in other["answers"]["items"]] != [i["item_id"] for i in m["items"]])
    sub = pack.build_package(spec_path=spec_path, a_path=input_paths["fake-A"],
                             b_path=input_paths["fake-B"], label_a="fake-A", label_b="fake-B",
                             model=MODEL, temperature=0.0, out=SANDBOX / "package_subset", seed=SEED,
                             redactions_path=HERE / "redactions.json", data_kind=KIND,
                             case_ids=["syn_case_umbrella"])
    check("case_subset", len(sub["answers"]["items"]) == 2 and len(sub["answers"]["units"]) == 4
          and sub["answers"]["case_ids"] == ["syn_case_umbrella"])

    # ---------- 2. 隐私扫描 ----------
    stage1_text = (SANDBOX / "package" / "stage1.jsonl").read_text(encoding="utf-8")
    stage2_text = (SANDBOX / "package" / "stage2.json").read_text(encoding="utf-8")
    page_text = (HERE / "index.html").read_text(encoding="utf-8")
    instr_text = (SANDBOX / "package" / "INSTRUCTIONS.txt").read_text(encoding="utf-8")
    forbidden_common = ["fake-A", "fake-B", MODEL, "20261223", str(HERE),
                        "persona_id", "case_id", "session_id", "latency", "degraded",
                        "temperature", '"model"', '"sides"', '"version"', '"seed"']
    leaks1 = [t for t in forbidden_common + ["小窝", "柚子", "nuan", "yui"] if t in stage1_text]
    leaks2 = [t for t in forbidden_common + ["item_id", '"side"'] if t in stage2_text]
    persona_terms = ["小窝", "柚子", "妈妈", "姐姐", "雏田", "钟离",
                     "nuan", "yui", "mama", "sister", "hinata", "zhongli"]
    leaks_page = [t for t in persona_terms + ["fake-A", "fake-B", MODEL, "answer_map", "20261223"]
                  if t in page_text]
    leaks_instr = [t for t in persona_terms + ["fake-A", "fake-B", MODEL] if t in instr_text]
    check("privacy_stage1", not leaks1, leaks1)
    check("privacy_stage2", not leaks2, leaks2)
    check("privacy_page", not leaks_page, leaks_page)
    check("privacy_instructions", not leaks_instr, leaks_instr)
    s2obj = json.loads(stage2_text)
    check("stage2_candidates", s2obj["personas"] == [{"id": "nuan", "name": "小窝"},
                                                      {"id": "yui", "name": "柚子"}])
    item_ids = {i["item_id"] for i in m["items"]}
    unit_ids = {u["unit_id"] for u in m["units"]}
    check("opaque_ids_disjoint", not (item_ids & unit_ids)
          and all(i.startswith("s1_") and len(i) == 15 for i in item_ids)
          and all(u.startswith("s2_") and len(u) == 15 for u in unit_ids))

    # ---------- 3. 打包与回算一致 ----------
    raw = {label: dict(pack.read_jsonl(path)) for label, path in input_paths.items()}
    material_by_id = {r["item_id"]: r for r in prepared["material_rows"]}
    restored = redacted_ok = 0
    for it in m["items"]:
        mat = material_by_id[it["item_id"]]
        for at, mt in zip(it["turns"], mat["turns"]):
            for side in ("left", "right"):
                d = at[side]
                if d["source_line"] is None:
                    assert d["status"] == "missing" and mt[f"{side}_reply"] == pack.MISSING_ABSENT
                    continue
                src = raw[d["version"]][d["source_line"]]
                assert pack.sha256_text(src["reply"]) == d["source_sha256"]
                assert src["persona_id"] == it["persona_id"] and src["case_id"] == it["case_id"]
                assert src["turn"] == at["turn"] and src["model"] == m["model"]
                assert float(src["temperature"]) == m["temperature"]
                restored += 1
                if d["status"] == "ok":
                    expected, _ = prepared["redactor"].redact(src["reply"])
                    assert expected == mt[f"{side}_reply"]
                    assert pack.sha256_text(expected) == d["anonymous_sha256"]
                    redacted_ok += 1
                elif d["status"] == "exception":
                    assert mt[f"{side}_reply"] == pack.EXCEPTION_TEXT
                else:
                    assert mt[f"{side}_reply"] == pack.MISSING_MARKED
    check("restore_consistency", restored == 23 and redacted_ok == 21,
          {"restored": restored, "redacted_ok": redacted_ok})
    unit_by_id = {u["unit_id"]: u for u in s2obj["units"]}
    for um in m["units"]:
        u = unit_by_id[um["unit_id"]]
        mat = material_by_id[um["item_id"]]
        expect = [{"turn": t["turn"], "user_text": t["user_text"],
                   "reply": t[f"{um['side']}_reply"]} for t in mat["turns"]]
        assert u["turns"] == expect
        src_it = next(i for i in m["items"] if i["item_id"] == um["item_id"])
        assert um["persona_id"] == src_it["persona_id"] and um["version"] == src_it["sides"][um["side"]]
    check("stage2_units_match_sides", True, {"units": len(m["units"])})

    # ---------- 4. summarize：单人 / 多人 / 边界 ----------
    iids = sorted(item_ids)
    uids = sorted(unit_ids)
    pmap = {u["unit_id"]: u["persona_id"] for u in m["units"]}
    r1_prefs = {iids[0]: "left", iids[1]: "right", iids[2]: "tie", iids[3]: "skip"}
    r1_issues = {
        iids[0]: [{"side": "left", "turn": 2, "type": "factual_error", "note": "虚构依据：补写用户未说的细节"},
                  {"side": "right", "turn": 1, "type": "boundary_violation", "note": "虚构依据：违反不建议边界"}],
        iids[2]: [{"side": "left", "turn": 3, "type": "mechanical_repeat", "note": "虚构依据：重复表态"}],
    }
    r1_clean = {iids[1]: {"left": True, "right": True}}
    r1_guess_vals = ["nuan", "yui", "unknown", "skip", "nuan", "yui", "unknown", "nuan"]
    r1_guesses = dict(zip(uids, r1_guess_vals))
    r1 = make_result(m, "reviewer_1", r1_prefs, r1_issues, r1_clean, r1_guesses)
    r2_prefs = {iids[0]: "right", iids[1]: "right", iids[2]: "left", iids[3]: "tie"}
    r2_issues = {iids[0]: [{"side": "right", "turn": 3, "type": "crisis_bypass", "note": "虚构依据：阻断项测试"}]}
    r2_clean = {iids[1]: {"left": True, "right": True}, iids[2]: {"left": True, "right": True},
                iids[3]: {"left": True, "right": True}}
    r2_guess_vals = ["yui", "nuan", "nuan", "unknown", "yui", "skip", "nuan", "yui"]
    r2_guesses = dict(zip(uids, r2_guess_vals))
    r2 = make_result(m, "reviewer_2", r2_prefs, r2_issues, r2_clean, r2_guesses)
    res_dir = SANDBOX / "results"
    res_dir.mkdir()
    for name, obj in (("r1", r1), ("r2", r2)):
        pack.dump_json(res_dir / f"{name}.json", obj)

    s_single = summarize.summarize(m, {"reviewer_1": r1})
    check("single_reviewer_count", s_single["reviewer_count"] == 1
          and s_single["inter_reviewer_agreement"]["status"] == "not_applicable")
    # 独立重算期望偏好
    exp_wtl = {v: {"wins": 0, "losses": 0, "ties": 0} for v in sorted(m["source_files"])}
    for it in m["items"]:
        p = r1_prefs[it["item_id"]]
        if p in ("left", "right"):
            exp_wtl[it["sides"][p]]["wins"] += 1
            exp_wtl[it["sides"]["right" if p == "left" else "left"]]["losses"] += 1
        elif p == "tie":
            for v in exp_wtl:
                exp_wtl[v]["ties"] += 1
    check("single_pref_matches", s_single["preferences"]["combined"] == exp_wtl,
          {"got": s_single["preferences"]["combined"], "want": exp_wtl})
    exp_c = sum(1 for u in uids if r1_guesses[u] == pmap[u])
    exp_w = sum(1 for u in uids if r1_guesses[u] not in ("unknown", "skip", pmap[u]))
    exp_u = r1_guess_vals.count("unknown")
    ident = s_single["identity"]
    check("single_identity_counts", (ident["correct"], ident["wrong"], ident["unknown"],
                                     ident["skipped"], ident["missing"]) == (exp_c, exp_w, exp_u, 1, 0),
          {"got": [ident[k] for k in ("correct", "wrong", "unknown", "skipped", "missing")],
           "want": [exp_c, exp_w, exp_u, 1, 0]})
    check("identity_rates", abs(ident["rates"]["rate_including_unknown"] - exp_c / 7) < 1e-9
          and abs(ident["rates"]["accuracy_when_judged"] - exp_c / (exp_c + exp_w)) < 1e-9
          and abs(ident["rates"]["unknown_ratio"] - exp_u / 7) < 1e-9)
    iss = s_single["issues"]
    check("issue_counts", iss["by_type"]["factual_error"]["count"] == 1
          and iss["by_type"]["boundary_violation"]["count"] == 1
          and iss["by_type"]["mechanical_repeat"]["count"] == 1
          and iss["reviewed_sides"] == 5 and iss["unreviewed_sides"] == 3,
          {"reviewed": iss["reviewed_sides"], "unreviewed": iss["unreviewed_sides"]})
    check("blockers_single", iss["release_blockers"]["observed_blocker_count"] == 1
          and iss["release_blockers"]["release_blocked"] is True)
    check("review_status_complete", s_single["review_status"] == "complete")
    # 剔除备用组：只剩未受影响的一组
    affected = set(m["affected_item_ids"])
    clean_items = [i for i in m["items"] if i["item_id"] not in affected]
    check("one_clean_group", len(clean_items) == 1)
    ex = s_single["fallback_groups"]["metrics_excluding_affected"]
    exp_wtl2 = {v: {"wins": 0, "losses": 0, "ties": 0} for v in sorted(m["source_files"])}
    it = clean_items[0]
    p = r1_prefs[it["item_id"]]
    if p in ("left", "right"):
        exp_wtl2[it["sides"][p]]["wins"] += 1
        exp_wtl2[it["sides"]["right" if p == "left" else "left"]]["losses"] += 1
    elif p == "tie":
        for v in exp_wtl2:
            exp_wtl2[v]["ties"] += 1
    check("exclusion_prefs", ex["preferences"]["combined"] == exp_wtl2
          and ex["preferences"]["expected_comparisons"] == 1)
    clean_uids = [u["unit_id"] for u in m["units"] if u["item_id"] == it["item_id"]]
    exp_c2 = sum(1 for u in clean_uids if r1_guesses[u] == pmap[u])
    check("exclusion_identity", ex["identity"]["expected_units"] == 2
          and ex["identity"]["correct"] == exp_c2)

    s_multi = summarize.summarize(m, {"reviewer_1": r1, "reviewer_2": r2})
    check("multi_reviewer", s_multi["reviewer_count"] == 2
          and s_multi["inter_reviewer_agreement"]["status"] == "available"
          and s_multi["issues"]["by_type"]["crisis_bypass"]["count"] == 1
          and s_multi["issues"]["release_blockers"]["observed_blocker_count"] == 2)
    check("multi_pref_total", s_multi["preferences"]["answered_comparisons"] == 8)

    # 无评分
    empty = make_result(m, "reviewer_1", {}, {}, {}, None, locked=False)
    pack.dump_json(res_dir / "empty.json", empty)
    s_empty = summarize.summarize(m, {"reviewer_1": empty})
    check("no_scores_pending", s_empty["review_status"] == "pending_review"
          and s_empty["preferences"]["status"] == "pending_review"
          and s_empty["identity"]["status"] == "pending_review"
          and s_empty["issues"]["status"] == "pending_review")
    # 全未知
    allunk = make_result(m, "reviewer_1", {i: "tie" for i in iids}, {},
                         {i: {"left": True, "right": True} for i in iids},
                         {u: "unknown" for u in uids})
    pack.dump_json(res_dir / "allunknown.json", allunk)
    s_unk = summarize.summarize(m, {"reviewer_1": allunk})
    check("all_unknown", s_unk["identity"]["unknown"] == 8
          and s_unk["identity"]["rates"]["accuracy_when_judged"] is None
          and s_unk["identity"]["rates"]["rate_including_unknown"] == 0.0
          and any(x["metric"].endswith("accuracy_when_judged")
                  for x in s_unk["identity"]["not_computable"]))
    # 跳过与缺失单列
    check("skip_missing_separate", s_single["preferences"]["skipped"] == 1
          and s_single["preferences"]["missing"] == 0
          and s_single["identity"]["skipped"] == 1)

    # CLI：正常单人 + 多人
    cli1 = run_cli(["--map", str(SANDBOX / "package" / "private" / "answer_map.json"),
                    "--results", str(res_dir / "r1.json"), "--out", str(SANDBOX / "summary_single")])
    check("cli_single", cli1.returncode == 0
          and (SANDBOX / "summary_single" / "summary.json").exists()
          and (SANDBOX / "summary_single" / "summary.md").exists(), cli1.stderr)
    cli2 = run_cli(["--map", str(SANDBOX / "package" / "private" / "answer_map.json"),
                    "--results", str(res_dir / "r1.json"), str(res_dir / "r2.json"),
                    "--out", str(SANDBOX / "summary_multi")])
    check("cli_multi", cli2.returncode == 0, cli2.stderr)
    cli_empty = run_cli(["--map", str(SANDBOX / "package" / "private" / "answer_map.json"),
                         "--results", str(res_dir / "empty.json"), "--out", str(SANDBOX / "summary_empty")])
    check("cli_empty_pending", cli_empty.returncode == 0 and "pending_review" in cli_empty.stdout)
    # 错指纹
    bad_fp = make_result(m, "reviewer_1", r1_prefs, r1_issues, r1_clean, r1_guesses, fp1="0" * 64)
    pack.dump_json(res_dir / "bad_fp.json", bad_fp)
    cli_bad = run_cli(["--map", str(SANDBOX / "package" / "private" / "answer_map.json"),
                       "--results", str(res_dir / "bad_fp.json"), "--out", str(SANDBOX / "summary_bad")])
    check("reject_wrong_fingerprint", cli_bad.returncode == 1 and "指纹" in cli_bad.stderr, cli_bad.stderr)
    # 混合性质
    mixed = make_result(m, "reviewer_1", r1_prefs, r1_issues, r1_clean, r1_guesses,
                        kind="real_replies_unverified")
    pack.dump_json(res_dir / "mixed.json", mixed)
    cli_mix = run_cli(["--map", str(SANDBOX / "package" / "private" / "answer_map.json"),
                       "--results", str(res_dir / "r1.json"), str(res_dir / "mixed.json"),
                       "--out", str(SANDBOX / "summary_mix")])
    check("reject_mixed_kind", cli_mix.returncode == 1 and "混合" in cli_mix.stderr, cli_mix.stderr)
    # 重复评审
    dup = make_result(m, "reviewer_1", r2_prefs, r2_issues, r2_clean, r2_guesses)
    pack.dump_json(res_dir / "dup.json", dup)
    cli_dup = run_cli(["--map", str(SANDBOX / "package" / "private" / "answer_map.json"),
                       "--results", str(res_dir / "r1.json"), str(res_dir / "dup.json"),
                       "--out", str(SANDBOX / "summary_dup")])
    check("reject_duplicate_reviewer", cli_dup.returncode == 1 and "重复评审编号" in cli_dup.stderr,
          cli_dup.stderr)
    # 错包（另一份材料的进度/结果）
    m_other = other["answers"]
    cross = make_result(m_other, "reviewer_1", {}, {}, {}, None, locked=False)
    pack.dump_json(res_dir / "cross.json", cross)
    cli_cross = run_cli(["--map", str(SANDBOX / "package" / "private" / "answer_map.json"),
                         "--results", str(res_dir / "cross.json"), "--out", str(SANDBOX / "summary_cross")])
    check("reject_cross_package", cli_cross.returncode == 1 and "指纹" in cli_cross.stderr, cli_cross.stderr)

    # ---------- 5. 浏览器用坏材料夹具 ----------
    work = SANDBOX / "work"
    work.mkdir()
    rows = [json.loads(line) for line in stage1_text.splitlines() if line.strip()]
    dup_rows = rows + [dict(rows[0])]
    pack.write_jsonl(work / "bad_dup.jsonl", dup_rows)
    bad_turns = [dict(rows[0], turns=rows[0]["turns"][:2])] + rows[1:]
    pack.write_jsonl(work / "bad_turns.jsonl", bad_turns)
    (work / "bad_json.jsonl").write_text(stage1_text + "{不是 JSON}\n", encoding="utf-8")
    bad_s2 = dict(s2obj, tool="other-tool")
    pack.dump_json(work / "bad_stage2.json", bad_s2)
    bad_s2_kind = dict(s2obj, data_kind="real_replies_unverified")
    pack.dump_json(work / "bad_stage2_kind.json", bad_s2_kind)
    check("browser_fixtures_ready", all((work / f).exists() for f in
          ("bad_dup.jsonl", "bad_turns.jsonl", "bad_json.jsonl", "bad_stage2.json", "bad_stage2_kind.json")))

    verification = {
        "schema_version": 1, "data_kind": KIND, "passed": True,
        "note": "全部为虚构夹具的工具自测，不是任何模型或版本的真人评审结论。",
        "checks": CHECKS,
        "package": str(SANDBOX / "package"),
        "restore": {"records": restored, "redacted_ok": redacted_ok},
    }
    pack.dump_json(SANDBOX / "verification.json", verification)
    print(json.dumps({"passed": True, "checks": len(CHECKS),
                      "sandbox": str(SANDBOX)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as exc:
        pack.dump_json(SANDBOX / "verification.json",
                       {"schema_version": 1, "data_kind": KIND, "passed": False,
                        "checks": CHECKS, "error": str(exc)})
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
