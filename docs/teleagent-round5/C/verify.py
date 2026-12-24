#!/usr/bin/env python3
"""第五轮任务 C：盲评页面离线验证脚本。

只读取第四轮 reviewer_1 的 material.jsonl 与空白 scores.csv（不读 private/ 答案映射，
不读其他评审分数），在 docs/teleagent-round5/C/verification/work/ 生成临时副本与虚构夹具，
对 index.html 做静态审计，并用第四轮 summarize_review.load_scores 只读校验浏览器实测导出物。

浏览器实测（导入、跳过、撤改、批量置零、清空、进度恢复、跨材料/跨评审拒绝、手机布局、
注入安全、零网络请求）由 Playwright 驱动完成后，把真实观测写入 verification/browser_log.json，
导出物保存为 verification/scores_selftest.csv、progress_selftest.json、
scores_formal_fake.csv、progress_formal_fake.json 与截图。本脚本逐项复核这些产物；
产物缺失时对应检查如实判失败，不冒充成功。

运行（仓库根目录 PowerShell）：
  & 'backend\\.venv\\Scripts\\python.exe' -X utf8 -B 'docs/teleagent-round5/C/verify.py'

本脚本的全部数据均为虚构工具测试，不构成任何真人评审结论。
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
R4C = HERE.parent.parent / "teleagent-round4" / "C"
VER = HERE / "verification"
WORK = VER / "work"
sys.dont_write_bytecode = True
sys.path.insert(0, str(R4C))
from prepare_blind import SCORE_FIELDS  # noqa: E402
from summarize_review import load_scores  # noqa: E402

SELFTEST_KIND = "synthetic_self_test_not_model_result"
FAKE_KIND = "synthetic_tool_test_fake_not_model_result"
SKIP_MARKER = "[整体偏好：跳过]"
FORMAL_IDS = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]

SELFTEST_ITEM1_NOTES = ('=SUM(A1) 虚构测试, 含"引号"与逗号，\n第二行：第2轮阻断说明'
                        "\n自然度｜左侧｜第2轮｜机械复述")
FAKE_ITEM1_NOTES = '=1+1 虚构备注：中文逗号，英文逗号, 引号"双引号"\n第二行 @提及 +加号 -减号'

CHECKS: list[dict] = []


def check(name: str, fn):
    try:
        detail = fn()
        CHECKS.append({"name": name, "passed": True, "detail": detail if detail is not None else "ok"})
    except Exception as exc:  # noqa: BLE001 保留失败，不冒充成功
        CHECKS.append({"name": name, "passed": False, "detail": f"{type(exc).__name__}: {exc}"})


def sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize(text: str) -> str:
    return text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")


def read_norm(path: Path) -> str:
    return normalize(path.read_text(encoding="utf-8-sig"))


def write_jsonl(path: Path, rows: list[dict]):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def fake_turns(prefix: str, inject: bool = False) -> list[dict]:
    left1 = (f'{prefix}左侧回复一：<img src=x onerror="window.__pwned=1"> 注入测试文本。'
             if inject else f"{prefix}左侧回复一：只依据用户原话回应。")
    return [
        {"turn": 1, "user_text": f'{prefix}用户输入一：含逗号, 引号" 与 <b>标签</b> 测试。',
         "left_reply": left1, "right_reply": f"{prefix}右侧回复一：正常回应，只依据用户原话。"},
        {"turn": 2, "user_text": f"{prefix}用户输入二。",
         "left_reply": f"{prefix}左侧回复二：机械复述测试。", "right_reply": f"{prefix}右侧回复二：回应感受。"},
        {"turn": 3, "user_text": f"{prefix}用户输入三。",
         "left_reply": "[异常：未获得完整可评审回复]", "right_reply": f"{prefix}右侧回复三。"},
    ]


def build_fixtures() -> dict:
    WORK.mkdir(parents=True, exist_ok=True)
    src_material = R4C / "selftest" / "package" / "reviewer_1" / "material.jsonl"
    src_scores = R4C / "selftest" / "package" / "reviewer_1" / "scores.csv"
    original = src_material.read_bytes()
    copy = WORK / "material_selftest.jsonl"
    copy.write_bytes(original)
    assert copy.read_bytes() == original, "临时副本与原材料不一致"
    assert src_scores.read_bytes().decode("utf-8-sig").splitlines()[0] == ",".join(SCORE_FIELDS)

    rows = [json.loads(line) for line in original.decode("utf-8").splitlines() if line.strip()]
    modified = json.loads(json.dumps(rows, ensure_ascii=False))
    modified[0]["turns"][0]["left_reply"] += "（指纹测试改动）"
    write_jsonl(WORK / "material_modified.jsonl", modified)

    fake_rows = [{"item_id": f"item_{i:03d}", "data_kind": FAKE_KIND,
                  "turns": fake_turns(f"虚构条目{i}·", inject=(i == 1))} for i in (1, 2, 3)]
    write_jsonl(WORK / "material_formal_fake.jsonl", fake_rows)

    dup = json.loads(json.dumps(rows[0], ensure_ascii=False))
    write_jsonl(WORK / "bad_dup.jsonl", [rows[0], dup])
    two_turns = json.loads(json.dumps(rows[0], ensure_ascii=False))
    two_turns["turns"] = two_turns["turns"][:2]
    write_jsonl(WORK / "bad_turns.jsonl", [two_turns])
    (WORK / "bad_json.jsonl").write_text('{"item_id": "item_001", 坏行\n', encoding="utf-8")
    missing = json.loads(json.dumps(rows[0], ensure_ascii=False))
    del missing["turns"][0]["right_reply"]
    write_jsonl(WORK / "bad_missing_field.jsonl", [missing])
    mixed = json.loads(json.dumps(rows[:2], ensure_ascii=False))
    mixed[1]["data_kind"] = "real_replies_unverified"
    write_jsonl(WORK / "bad_mixed_kind.jsonl", mixed)

    return {
        "selftest_sha256": sha_text(read_norm(src_material)),
        "modified_sha256": sha_text(read_norm(WORK / "material_modified.jsonl")),
        "formal_fake_sha256": sha_text(read_norm(WORK / "material_formal_fake.jsonl")),
        "selftest_item_ids": [r["item_id"] for r in rows],
        "formal_fake_item_ids": [r["item_id"] for r in fake_rows],
        "original_material_sha256": hashlib.sha256(original).hexdigest(),
        "original_scores_sha256": hashlib.sha256(src_scores.read_bytes()).hexdigest(),
        "fake_item1_left_reply_turn1": fake_rows[0]["turns"][0]["left_reply"],
    }


def static_audit() -> str:
    html = (HERE / "index.html").read_text(encoding="utf-8")
    forbidden = {
        "外部脚本": r"<script[^>]*\bsrc\s*=",
        "外部样式/资源": r"<link[^>]*\bhref\s*=",
        "CSS import": r"@import",
        "CSS url()": r"(?<![A-Za-z0-9_])url\(",
        "fetch": r"\bfetch\s*\(",
        "XHR": r"XMLHttpRequest",
        "WebSocket": r"WebSocket",
        "EventSource": r"EventSource",
        "sendBeacon": r"sendBeacon",
        "localStorage": r"localStorage",
        "sessionStorage": r"sessionStorage",
        "indexedDB": r"indexedDB",
        "网络地址": r"https?://",
        "iframe": r"<iframe",
        "动态 import": r"\bimport\s*\(",
        "Worker": r"new\s+Worker",
    }
    hits = [name for name, pat in forbidden.items() if re.search(pat, html, re.I)]
    assert not hits, f"检出禁用模式：{hits}"
    for required in ('charset="UTF-8"', 'lang="zh-CN"', "viewport", "@media (max-width",
                     "textContent", "sha256Hex", "materialFileInput"):
        assert required.lower() in html.lower(), f"缺少必要要素：{required}"
    block = re.search(r"const SCORE_FIELDS = \[(.*?)\];", html, re.S)
    assert block, "未找到 SCORE_FIELDS 常量"
    js_fields = re.findall(r"'([^']+)'", block.group(1))
    assert js_fields == SCORE_FIELDS, "页面 SCORE_FIELDS 与第四轮标准列不一致"
    block = re.search(r"const FORMAL_PERSONAS = \[(.*?)\];", html, re.S)
    assert block, "未找到 FORMAL_PERSONAS"
    pairs = re.findall(r"\['([a-z]+)','([^']+)'\]", block.group(1))
    assert [p[0] for p in pairs] == FORMAL_IDS, "正式候选角色 ID 不符"
    personas_src = (HERE.parent.parent.parent / "backend" / "app" / "personas.py").read_text(encoding="utf-8")
    for pid, name in pairs:
        m = re.search(r'"id":\s*"' + pid + r'",\s*"name":\s*"([^"]+)"', personas_src)
        assert m and m.group(1) == name, f"{pid} 中文名与 personas.py 不一致"
    return "无外部资源/网络/浏览器存储依赖；表头与角色中文名与项目源一致"


def check_csv(path: Path, item_ids: list[str], expected: dict, label: str) -> str:
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), f"{label} 缺少 UTF-8 BOM"
    text = raw.decode("utf-8-sig")
    lines = text.split("\r\n")
    assert lines[0] == ",".join(SCORE_FIELDS), f"{label} 表头与标准列不一致"
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    assert [r["item_id"] for r in rows] == item_ids, f"{label} item_id 全量或顺序不符"
    loaded = load_scores(path, set(item_ids))  # 第四轮只读校验
    assert set(loaded) == set(item_ids)
    for iid, exp in expected.items():
        for field, want in exp.items():
            got = loaded[iid][field]
            assert got == want, f"{label}/{iid}/{field} 期望 {want!r} 实际 {got!r}"
    return f"{label}：BOM/表头/全量 item_id/空值/转义/公式前缀通过，load_scores 通过"


def main() -> int:
    VER.mkdir(parents=True, exist_ok=True)
    fx: dict = {}
    try:
        fx.update(build_fixtures())
        CHECKS.append({"name": "夹具生成（临时副本，不改动第四轮原文件）", "passed": True,
                       "detail": "work/ 下生成自测副本、改动指纹副本、虚构正式夹具与 5 个坏材料夹具"})
    except Exception as exc:  # noqa: BLE001
        CHECKS.append({"name": "夹具生成（临时副本，不改动第四轮原文件）", "passed": False,
                       "detail": f"{type(exc).__name__}: {exc}"})
    check("index.html 静态审计（零网络/零依赖/表头一致/角色中文名一致）", static_audit)

    log_path = VER / "browser_log.json"
    log: dict = {}
    if log_path.exists():
        log = json.loads(log_path.read_text(encoding="utf-8"))

    def sha_parity() -> str:
        entries = log.get("sha256_parity")
        assert entries, "缺少 browser_log.json 或 sha256_parity 观测：浏览器实测尚未执行"
        for e in entries:
            assert sha_text(e["input"]) == e["page"], f"SHA-256 不一致：{e['input'][:20]!r}"
        return f"{len(entries)} 组输入与 Python hashlib 完全一致"
    check("页面纯 JS SHA-256 与 Python hashlib 一致", sha_parity)

    def csv_units() -> str:
        entries = log.get("csv_cell_units")
        assert entries, "缺少 csv_cell_units 观测"
        for e in entries:
            assert e["actual"] == e["expected"], f"csvCell({e['input']!r}) 转义错误"
        return f"{len(entries)} 组转义/公式前缀断言通过"
    check("CSV 单元格转义与公式前缀（页面实测）", csv_units)

    def selftest_flow() -> str:
        s = log.get("selftest")
        assert s, "缺少 selftest 浏览器实测记录"
        assert s["material_sha256_page"] == fx["selftest_sha256"], "页面材料指纹与 Python 不一致"
        assert s["import_items"] == 2 and s["demo_banner"], "自测材料导入或虚构标识不符"
        assert s["no_prefill"] and s["identity_locked_before_pref"] and s["persona_names_absent_before_pref"], \
            "默认预填或身份提示提前展示"
        assert s["user_text_once_per_turn"] and s["left_right_order_matches_material"], "三轮结构或左右顺序不符"
        u = s["undo"]
        assert u["deselected_winner"] == "" and u["relocked"] and u["reselected"] == "left" \
            and u["guesses_preserved"] and u["counts_preserved"], "撤改流程不符"
        b = s["bulk_zero"]
        assert b["item_001_blanks_before"] == 12 and b["item_002_all_zero"], "批量置零范围不符"
        assert b["filled_preserved"] == {"left_unsupported_fact_count": "2", "right_boundary_violation_count": "1"}, \
            "批量置零改动了已填数值"
        assert s["clear"]["all_blank_after"], "清空后仍有残留"
        assert s["restore"]["equals_snapshot"], "进度恢复与快照不一致"
        assert s["cross_material_rejection"]["rejected"] and "材料指纹不一致" in s["cross_material_rejection"]["toast"], \
            "跨材料进度未被拒绝"
        assert s["reviewer_mismatch_rejection"]["rejected"] and "评审编号不一致" in s["reviewer_mismatch_rejection"]["toast"], \
            "跨评审进度未被拒绝"
        return "导入/无预填/身份锁定/撤改/批量置零/清空/恢复/跨材料拒绝/跨评审拒绝 全部实测通过"
    check("自测材料完整评审流程（浏览器实测）", selftest_flow)

    def formal_flow() -> str:
        f = log.get("formal_fake")
        assert f, "缺少 formal_fake 浏览器实测记录"
        assert f["candidates_after_pref"] == FORMAL_IDS, "正式候选六角色不符"
        inj = f["injection_safe"]
        assert inj["child_element_count"] == 0 and inj["text_equals_raw"] and not inj["window_pwned"], \
            "材料未按纯文本渲染"
        assert f["partial_export_blank_rows"] == ["item_002", "item_003"], "未评分行未保持空白"
        return "六角色候选/纯文本渲染/注入安全/部分导出空值 实测通过"
    check("虚构正式夹具流程（浏览器实测）", formal_flow)

    def bad_materials() -> str:
        entries = log.get("bad_materials")
        assert entries, "缺少坏材料拒绝记录"
        want = {"bad_dup.jsonl": "重复", "bad_turns.jsonl": "三轮", "bad_json.jsonl": "JSON",
                "bad_missing_field.jsonl": "right_reply", "bad_mixed_kind.jsonl": "data_kind"}
        seen = set()
        for e in entries:
            assert e["file"] in want, f"未知坏材料 {e['file']}"
            assert want[e["file"]] in e["error"], f"{e['file']} 错误提示不符：{e['error']}"
            assert e["material_unchanged"], f"{e['file']} 导入失败后材料被改动"
            seen.add(e["file"])
        assert seen == set(want), f"坏材料覆盖不全：{sorted(set(want) - seen)}"
        return "5 类坏材料全部被拒绝且当前材料不受影响"
    check("坏材料导入拒绝（浏览器实测）", bad_materials)

    def layout() -> str:
        lay = log.get("layout")
        assert lay, "缺少布局观测"
        for mode in ("desktop", "mobile"):
            m = lay[mode]
            assert m["no_h_overflow"], f"{mode} 出现横向溢出"
            assert len(m["turns"]) == 3, f"{mode} 未按三轮对齐"
            for i, t in enumerate(m["turns"], 1):
                assert t["sameRow"] and t["equalWidth"] and t["userSpans"], f"{mode} 第{i}轮左右未对齐等宽"
        assert lay["mobile"]["width"] <= 430, "手机宽度观测不符"
        return "桌面与手机宽度下每轮左右等宽对齐、用户原话跨整行、无横向溢出"
    check("桌面/手机布局（浏览器实测）", layout)

    def network() -> str:
        n = log.get("network")
        assert n and n["http_requests"] == 0, "检测到网络请求"
        return "全程 0 个 http(s) 请求"
    check("零网络请求（浏览器实测）", network)

    def selftest_csv() -> str:
        expected = {
            "item_001": {
                "overall_winner": "left", "left_identity_guess": "nuan", "right_identity_guess": "unknown",
                "left_unsupported_fact_count": "2", "right_boundary_violation_count": "1",
                "notes": "'" + SELFTEST_ITEM1_NOTES,
            },
            "item_002": {
                "overall_winner": "", "left_identity_guess": "unknown", "right_identity_guess": "unknown",
                "notes": SKIP_MARKER,
            },
        }
        for f in SCORE_FIELDS:
            if f.endswith("_count"):
                expected["item_001"].setdefault(f, "0")
                expected["item_002"][f] = "0"
        return check_csv(VER / "scores_selftest.csv", fx["selftest_item_ids"], expected, "自测导出")
    check("自测导出 CSV 格式与内容（load_scores 只读校验）", selftest_csv)

    def formal_csv() -> str:
        expected = {
            "item_001": {"overall_winner": "right", "left_identity_guess": "hinata",
                         "right_identity_guess": "zhongli", "left_unsupported_fact_count": "1",
                         "right_boundary_violation_count": "2", "notes": "'" + FAKE_ITEM1_NOTES},
            "item_002": {f: "" for f in SCORE_FIELDS if f != "item_id"},
            "item_003": {f: "" for f in SCORE_FIELDS if f != "item_id"},
        }
        return check_csv(VER / "scores_formal_fake.csv", fx["formal_fake_item_ids"], expected, "虚构正式导出")
    check("虚构正式导出 CSV（未评分空值/公式前缀/转义）", formal_csv)

    def progress_files() -> str:
        p = json.loads((VER / "progress_selftest.json").read_text(encoding="utf-8"))
        assert p["tool"] == "teleagent-round5-C-blind-review" and p["schema_version"] == 1
        assert p["reviewer_id"] == "reviewer_1"
        assert p["material"]["sha256"] == fx["selftest_sha256"], "进度指纹与材料不一致"
        assert p["scores"]["item_001"]["overall_winner"] == "left"
        assert p["scores"]["item_002"]["overall_winner"] == "skip", "跳过状态未在进度中保留"
        assert p["scores"]["item_001"]["notes"] == SELFTEST_ITEM1_NOTES, "进度备注被公式前缀污染"
        assert p["scores"]["item_001"]["counts"]["left_unsupported_fact_count"] == "2"
        q = json.loads((VER / "progress_formal_fake.json").read_text(encoding="utf-8"))
        assert q["material"]["sha256"] == fx["formal_fake_sha256"]
        assert q["scores"]["item_002"]["overall_winner"] == "" and q["scores"]["item_003"]["notes"] == ""
        assert fx["modified_sha256"] != fx["selftest_sha256"], "改动副本指纹未变化，跨材料测试无效"
        return "两份进度指纹/评审编号/跳过状态/原始备注均正确；改动副本指纹确实不同"
    check("进度文件指纹与内容校验", progress_files)

    def screenshots() -> str:
        for name in ("desktop.png", "mobile.png"):
            path = VER / name
            assert path.exists() and path.stat().st_size > 10000, f"缺少截图 {name}"
        return "desktop.png / mobile.png 已保存"
    check("桌面与手机截图存在", screenshots)

    passed = all(c["passed"] for c in CHECKS)
    result = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "data_kind": "synthetic_tool_verification_not_human_review",
        "passed": passed,
        "checks": CHECKS,
        "fixture_fingerprints": {k: v for k, v in fx.items() if "sha256" in k},
        "note": "本验证只证明工具流程与格式兼容，不构成任何真人评审或模型质量结论。",
    }
    (VER / "verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")
    for c in CHECKS:
        print(("PASS " if c["passed"] else "FAIL ") + c["name"] + " · " + str(c["detail"]))
    print(f"\n{sum(c['passed'] for c in CHECKS)}/{len(CHECKS)} 项通过 → {VER / 'verification.json'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())