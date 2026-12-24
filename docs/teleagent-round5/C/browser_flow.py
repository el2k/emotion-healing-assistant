#!/usr/bin/env python3
"""第五轮任务 C：盲评页面浏览器实测脚本（Playwright + 本机 Edge，headless）。

用第四轮 reviewer_1 自测材料（虚构）与本地生成的虚构夹具，实测：
导入校验、无预填、身份锁定、跳过、撤改、批量置零、清空、进度导出/恢复、
跨材料与跨评审拒绝、坏材料拒绝、纯文本渲染/注入安全、桌面与手机布局、零网络请求。
导出物与真实观测保存到 verification/，供 verify.py 离线复核。

运行（仓库根目录 PowerShell）：
  & 'backend\\.venv\\Scripts\\python.exe' -X utf8 -B 'docs/teleagent-round5/C/browser_flow.py'

说明：backend/.venv 未安装 playwright。本脚本优先直接 import；失败时只读借用
TeleAgent 运行时 Python（同为 3.12）已安装的 playwright 包，不安装、不修改任何环境。
全部数据为虚构工具测试，不构成真人评审结论。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
R4C = HERE.parent.parent / "teleagent-round4" / "C"
VER = HERE / "verification"
WORK = VER / "work"
sys.dont_write_bytecode = True

try:
    import playwright  # noqa: F401
except ImportError:
    borrowed = Path(os.environ.get("USERPROFILE", "")) / ".local/share/TeleAgent/runtimes/python/Lib/site-packages"
    if borrowed.exists():
        sys.path.append(str(borrowed))
    import playwright  # noqa: F401

from playwright.sync_api import sync_playwright  # noqa: E402

SELFTEST_MATERIAL = R4C / "selftest" / "package" / "reviewer_1" / "material.jsonl"
SELFTEST_ITEM1_NOTES_BASE = '=SUM(A1) 虚构测试, 含"引号"与逗号，\n第二行：第2轮阻断说明'
SELFTEST_ITEM1_NOTES = SELFTEST_ITEM1_NOTES_BASE + "\n自然度｜左侧｜第2轮｜机械复述"
FAKE_ITEM1_NOTES = '=1+1 虚构备注：中文逗号，英文逗号, 引号"双引号"\n第二行 @提及 +加号 -减号'
FORMAL_IDS = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]

LAYOUT_FN = """() => {
  const blocks = [...document.querySelectorAll('.turn-block')];
  const turns = blocks.map(b => {
    const u = b.querySelector('.user-row').getBoundingClientRect();
    const cs = [...b.querySelectorAll('.reply-card')].map(c => c.getBoundingClientRect());
    return {sameRow: Math.abs(cs[0].top - cs[1].top) < 2,
            equalWidth: Math.abs(cs[0].width - cs[1].width) < 2,
            userSpans: u.width > cs[0].width + cs[1].width - 2,
            leftWidth: cs[0].width, rightWidth: cs[1].width, userWidth: u.width};
  });
  return {width: window.innerWidth, turns,
          no_h_overflow: document.documentElement.scrollWidth <= window.innerWidth + 1};
}"""


def main() -> int:
    VER.mkdir(parents=True, exist_ok=True)
    if not (WORK / "material_modified.jsonl").exists():
        print("ERROR: 先运行 verify.py 生成夹具（verification/work/）", file=sys.stderr)
        return 1
    log: dict = {"recorded_at": datetime.now(timezone.utc).isoformat(),
                 "data_kind": "synthetic_tool_verification_not_human_review"}
    http_requests: list[str] = []
    exit_code = 0
    try:
      with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        page = ctx.new_page()
        page.on("request", lambda r: http_requests.append(r.url)
                if r.url.startswith(("http://", "https://")) else None)
        page.goto((HERE / "index.html").as_uri())
        page.wait_for_selector("#importPanel")
        log["tool_version"] = page.evaluate("__reviewTool.version")

        def ev(expr):
            return page.evaluate(expr)

        def scores():
            return json.loads(ev("JSON.stringify(__reviewTool.state.scores)"))

        def material_sha():
            return ev("__reviewTool.state.material && __reviewTool.state.material.sha256")

        def confirm_modal():
            page.wait_for_selector(".modal-overlay", timeout=4000)
            page.click(".modal .modal-actions button:last-child")
            page.wait_for_selector(".modal-overlay", state="detached", timeout=4000)

        def import_material(path: Path, expect_modal: bool = False):
            page.set_input_files("#materialFileInput", str(path))
            if expect_modal:
                confirm_modal()
            page.wait_for_function("() => !document.getElementById('reviewPanel').hidden", timeout=6000)

        def last_toast() -> str:
            page.wait_for_selector(".toast", timeout=6000)
            return ev("[...document.querySelectorAll('.toast')].map(t => t.textContent).pop()")

        def wait_toast(substr: str) -> str:
            page.wait_for_function(
                "(s) => [...document.querySelectorAll('.toast')].some(t => t.textContent.includes(s))",
                arg=substr, timeout=8000)
            return ev("[...document.querySelectorAll('.toast')].filter(t => t.textContent.includes("
                      + json.dumps(substr) + ")).map(t => t.textContent).pop()")

        def download(btn: str, out: Path):
            with page.expect_download(timeout=8000) as dl:
                page.click(btn)
            dl.value.save_as(str(out))

        def fill_count(field: str, value: str):
            page.fill(f'[data-field="{field}"]', value)

        def bulk_zero():
            page.click(".bulk-zero")
            confirm_modal()

        # ---------- 1. 自测材料导入与初始状态 ----------
        import_material(SELFTEST_MATERIAL)
        original_sha = material_sha()
        init = ev("""() => {
          const s = __reviewTool.state;
          const bodies = [...document.querySelectorAll('.reply-body')].map(b => b.textContent);
          const item = s.material.items[0];
          return {
            items: s.material.items.length,
            banner: document.getElementById('kindBadge').textContent,
            no_prefill: Object.values(s.scores).every(r => __reviewTool.recordStatus(r) === 'empty'),
            identity_locked: !!document.querySelector('#identityBlock .locked-note'),
            persona_names_absent: !/小窝|柚子|妈妈|姐姐|雏田|钟离/.test(document.body.innerText),
            user_text_once: document.querySelectorAll('.user-text').length === 3,
            order_matches: bodies[0] === item.turns[0].left_reply && bodies[1] === item.turns[0].right_reply
                           && bodies[2] === item.turns[1].left_reply && bodies[3] === item.turns[1].right_reply
          };
        }""")
        log["selftest"] = {
            "material_sha256_page": original_sha,
            "import_items": init["items"], "demo_banner": init["banner"],
            "no_prefill": init["no_prefill"], "identity_locked_before_pref": init["identity_locked"],
            "persona_names_absent_before_pref": init["persona_names_absent"],
            "user_text_once_per_turn": init["user_text_once"],
            "left_right_order_matches_material": init["order_matches"],
        }
        assert init["items"] == 2 and init["no_prefill"] and init["identity_locked"] \
            and init["persona_names_absent"] and init["user_text_once"] and init["order_matches"], init

        # ---------- 2. SHA-256 与 CSV 转义纯函数实测 ----------
        sha_inputs = ["", "abc", "中文测试：逗号，引号\"", "x" * 1000,
                      "第一行\n第二行\r\n第三行", json.dumps({"a": 1}, ensure_ascii=False)]
        log["sha256_parity"] = [
            {"input": t, "page": ev("__reviewTool.sha256Hex(" + json.dumps(t) + ")")} for t in sha_inputs]
        cell_cases = [
            ("=1+1", "'=1+1"), ("+1", "'+1"), ("-1", "'-1"), ("@x", "'@x"),
            ("a,b", '"a,b"'), ('say "hi"', '"say ""hi"""'), ("l1\nl2", '"l1\nl2"'),
            ("", ""), ("正常中文", "正常中文"), ("\tTab", "'\tTab"),
        ]
        log["csv_cell_units"] = [
            {"input": src, "expected": want,
             "actual": ev("__reviewTool.csvCell(" + json.dumps(src) + ")")} for src, want in cell_cases]

        # ---------- 3. item_001 完整评分 ----------
        page.click('.pref-btn:has-text("左侧更好")')
        page.select_option("#guess_left", "nuan")
        page.select_option("#guess_right", "unknown")
        fill_count("left_unsupported_fact_count", "2")
        fill_count("right_boundary_violation_count", "1")
        page.fill("#notesInput", SELFTEST_ITEM1_NOTES_BASE)
        page.select_option('select[aria-label="标签侧别"]', "左侧")
        page.select_option('select[aria-label="标签轮次"]', "第2轮")
        page.click('.tag-btn:has-text("机械复述")')
        assert page.input_value("#notesInput") == SELFTEST_ITEM1_NOTES
        blanks_before = ev("[...document.querySelectorAll('.count-grid input')].filter(i => i.value === '').length")
        assert blanks_before == 12, blanks_before
        bulk_zero()
        filled_preserved = ev("""() => {
          const c = __reviewTool.state.scores['item_001'].counts;
          return {left_unsupported_fact_count: c.left_unsupported_fact_count,
                  right_boundary_violation_count: c.right_boundary_violation_count};
        }""")
        zeros_ok = ev("Object.values(__reviewTool.state.scores['item_001'].counts).filter(v => v === '0').length")
        assert filled_preserved == {"left_unsupported_fact_count": "2", "right_boundary_violation_count": "1"}
        assert zeros_ok == 12
        log["selftest"]["bulk_zero"] = {"item_001_blanks_before": blanks_before,
                                        "filled_preserved": filled_preserved}

        # ---------- 4. item_002 跳过 ----------
        page.click("#nextBtn")
        page.click('.pref-btn:has-text("跳过本题")')
        page.select_option("#guess_left", "unknown")
        page.select_option("#guess_right", "unknown")
        bulk_zero()
        assert ev("Object.values(__reviewTool.state.scores['item_002'].counts).every(v => v === '0')")
        log["selftest"]["bulk_zero"]["item_002_all_zero"] = True
        snapshot = scores()

        # ---------- 5. 导出进度与 CSV ----------
        download("#exportProgressBtn", VER / "progress_selftest.json")
        download("#exportCsvBtn", VER / "scores_selftest.csv")

        # ---------- 6. 撤改（取消偏好再恢复，已填内容保留） ----------
        page.click("#prevBtn")
        page.click('.pref-btn:has-text("左侧更好")')   # 再点一次＝撤销
        deselected = ev("__reviewTool.state.scores['item_001'].overall_winner")
        relocked = ev("!!document.querySelector('#identityBlock .locked-note')")
        page.click('.pref-btn:has-text("左侧更好")')   # 重新选择
        after = ev("""() => {
          const r = __reviewTool.state.scores['item_001'];
          return {winner: r.overall_winner, left: r.left_identity_guess, right: r.right_identity_guess,
                  c1: r.counts.left_unsupported_fact_count, c2: r.counts.right_boundary_violation_count};
        }""")
        assert deselected == "" and relocked and after == {
            "winner": "left", "left": "nuan", "right": "unknown", "c1": "2", "c2": "1"}, after
        log["selftest"]["undo"] = {"deselected_winner": deselected, "relocked": relocked,
                                   "reselected": after["winner"],
                                   "guesses_preserved": after["left"] == "nuan" and after["right"] == "unknown",
                                   "counts_preserved": after["c1"] == "2" and after["c2"] == "1"}

        # ---------- 7. 清空（带确认）与进度恢复 ----------
        page.click("#clearBtn")
        confirm_modal()
        all_blank = ev("Object.values(__reviewTool.state.scores).every(r => __reviewTool.recordStatus(r) === 'empty')")
        assert all_blank
        log["selftest"]["clear"] = {"all_blank_after": all_blank}
        page.set_input_files("#progressFileInput", str(VER / "progress_selftest.json"))
        page.wait_for_function("() => __reviewTool.state.scores['item_001'].overall_winner === 'left'", timeout=6000)
        restored = scores()
        log["selftest"]["restore"] = {"equals_snapshot": restored == snapshot}
        assert restored == snapshot, "进度恢复与快照不一致"

        # ---------- 8. 跨材料拒绝 ----------
        import_material(WORK / "material_modified.jsonl", expect_modal=True)
        page.set_input_files("#progressFileInput", str(VER / "progress_selftest.json"))
        toast = wait_toast("材料指纹不一致")
        unchanged = ev("Object.values(__reviewTool.state.scores).every(r => __reviewTool.recordStatus(r) === 'empty')")
        log["selftest"]["cross_material_rejection"] = {"rejected": unchanged, "toast": toast}
        assert unchanged

        # ---------- 9. 跨评审编号拒绝 ----------
        import_material(SELFTEST_MATERIAL)
        page.fill("#reviewerIdInput", "reviewer_2")
        page.press("#reviewerIdInput", "Tab")
        page.set_input_files("#progressFileInput", str(VER / "progress_selftest.json"))
        toast = wait_toast("评审编号不一致")
        unchanged = ev("Object.values(__reviewTool.state.scores).every(r => __reviewTool.recordStatus(r) === 'empty')")
        log["selftest"]["reviewer_mismatch_rejection"] = {"rejected": unchanged, "toast": toast}
        assert unchanged
        page.fill("#reviewerIdInput", "reviewer_1")
        page.press("#reviewerIdInput", "Tab")

        # ---------- 10. 坏材料拒绝 ----------
        bad_entries = []
        for name in ("bad_dup.jsonl", "bad_turns.jsonl", "bad_json.jsonl",
                     "bad_missing_field.jsonl", "bad_mixed_kind.jsonl"):
            ev("document.getElementById('toastRoot').textContent = ''")
            page.set_input_files("#materialFileInput", str(WORK / name))
            page.wait_for_selector(".toast.error", timeout=6000)
            err = ev("[...document.querySelectorAll('.toast.error')].map(t => t.textContent).pop()")
            same = material_sha() == original_sha
            bad_entries.append({"file": name, "error": err.split("\n")[0] + " | " + err.split("\n")[1]
                                if "\n" in err else err, "material_unchanged": same})
            assert same, f"{name} 导入失败后材料被改动"
        log["bad_materials"] = bad_entries

        # ---------- 11. 虚构正式夹具：六候选、注入安全、部分导出 ----------
        import_material(WORK / "material_formal_fake.jsonl")
        page.click('.pref-btn:has-text("右侧更好")')
        cand = ev("[...document.querySelectorAll('#guess_left option')].map(o => o.value).filter(v => v && v !== 'unknown')")
        assert cand == FORMAL_IDS, cand
        page.select_option("#guess_left", "hinata")
        page.select_option("#guess_right", "zhongli")
        fill_count("left_unsupported_fact_count", "1")
        fill_count("right_boundary_violation_count", "2")
        page.fill("#notesInput", FAKE_ITEM1_NOTES)
        inject = ev("""() => {
          const b = document.querySelector('.reply-body');
          return {child_element_count: b.childElementCount, text: b.textContent,
                  window_pwned: !!window.__pwned};
        }""")
        fake_left1 = json.loads((WORK / "material_formal_fake.jsonl").read_text(encoding="utf-8")
                                .splitlines()[0])["turns"][0]["left_reply"]
        log["formal_fake"] = {
            "candidates_after_pref": cand,
            "injection_safe": {"child_element_count": inject["child_element_count"],
                               "text_equals_raw": inject["text"] == fake_left1,
                               "window_pwned": inject["window_pwned"]},
            "partial_export_blank_rows": [iid for iid, r in scores().items()
                                          if ev("__reviewTool.recordStatus(__reviewTool.state.scores["
                                              + json.dumps(iid) + "])") == "empty"],
        }
        assert inject["child_element_count"] == 0 and inject["text"] == fake_left1 and not inject["window_pwned"]
        download("#exportCsvBtn", VER / "scores_formal_fake.csv")
        download("#exportProgressBtn", VER / "progress_formal_fake.json")

        # ---------- 12. 布局与截图 ----------
        log["layout"] = {"desktop": ev(LAYOUT_FN)}
        ev("document.getElementById('toastRoot').textContent = ''")
        ev("window.scrollTo(0, 0)")
        page.wait_for_timeout(250)
        page.screenshot(path=str(VER / "desktop.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)
        log["layout"]["mobile"] = ev(LAYOUT_FN)
        ev("document.getElementById('toastRoot').textContent = ''")
        ev("window.scrollTo(0, 0)")
        page.wait_for_timeout(250)
        page.screenshot(path=str(VER / "mobile.png"), full_page=True)
        for mode in ("desktop", "mobile"):
            m = log["layout"][mode]
            assert m["no_h_overflow"] and len(m["turns"]) == 3, (mode, m)
            assert all(t["sameRow"] and t["equalWidth"] and t["userSpans"] for t in m["turns"]), (mode, m)

        log["network"] = {"http_requests": len(http_requests), "urls": http_requests[:10]}
        assert not http_requests, http_requests
        browser.close()
    except Exception as exc:  # noqa: BLE001 失败如实保留，不冒充成功
        log["error"] = f"{type(exc).__name__}: {exc}"
        log["passed"] = False
        exit_code = 1

    log.setdefault("passed", exit_code == 0)
    (VER / "browser_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
    if exit_code:
        print("ERROR: " + log["error"], file=sys.stderr)
        return exit_code
    print(json.dumps({"passed": True, "artifacts": sorted(x.name for x in VER.iterdir() if x.is_file()),
                      "http_requests": len(http_requests)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())