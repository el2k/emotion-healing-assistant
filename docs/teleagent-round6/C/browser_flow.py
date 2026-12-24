#!/usr/bin/env python3
"""第六轮任务 C：两阶段盲评页面浏览器实测脚本（Playwright + 本机 Edge，headless）。

前置：先运行 selftest.py 生成虚构沙箱 selftest/package。
实测：导入校验、无预填、锁定前不显示身份、问题标注/确认无问题/未评审区分、
跳过、撤改、第一阶段锁定与只读、第二阶段候选可见且无配对/偏好信息、
注入安全、进度导出/恢复、错包/错评审/阶段错配拒绝、坏材料拒绝、
桌面与手机布局、零网络请求，并调用 summarize.py 完成离线回算闭环。

运行（仓库根目录 PowerShell）：
  & 'backend\\.venv\\Scripts\\python.exe' -X utf8 -B 'docs/teleagent-round6/C/browser_flow.py'

说明：backend/.venv 未安装 playwright。本脚本优先直接 import；失败时只读借用
TeleAgent 运行时 Python（同为 3.12）已安装的 playwright 包，不安装、不修改任何环境。
全部数据为虚构工具测试，不构成真人评审结论。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
VER = HERE / "verification"
PKG = HERE / "selftest" / "package"
WORK = HERE / "selftest" / "work"
sys.dont_write_bytecode = True

try:
    import playwright  # noqa: F401
except ImportError:
    borrowed = Path(os.environ.get("USERPROFILE", "")) / ".local/share/TeleAgent/runtimes/python/Lib/site-packages"
    if borrowed.exists():
        sys.path.append(str(borrowed))
    import playwright  # noqa: F401

from playwright.sync_api import sync_playwright  # noqa: E402

KIND = "synthetic_self_test_not_model_result"
PERSONA_NAMES = ["小窝", "柚子", "妈妈", "姐姐", "雏田", "钟离"]
GUESS_CYCLE = ["nuan", "yui", "unknown", "skip", "nuan", "yui", "unknown", "nuan"]
NOTE_TEXT = '虚构备注：含逗号，引号"与换行\n第二行：第2轮阻断说明'

LAYOUT1_FN = """() => {
  const blocks = [...document.querySelectorAll('#conversation1 .turn-block')];
  const turns = blocks.map(b => {
    const u = b.querySelector('.user-row').getBoundingClientRect();
    const cs = [...b.querySelectorAll('.reply-card')].map(c => c.getBoundingClientRect());
    return {sameRow: Math.abs(cs[0].top - cs[1].top) < 2,
            equalWidth: Math.abs(cs[0].width - cs[1].width) < 2,
            userSpans: u.width > cs[0].width + cs[1].width - 2};
  });
  return {width: window.innerWidth, turns,
          no_h_overflow: document.documentElement.scrollWidth <= window.innerWidth + 1};
}"""
LAYOUT2_FN = """() => {
  const blocks = [...document.querySelectorAll('#conversation2 .turn-block')];
  const turns = blocks.map(b => {
    const u = b.querySelector('.user-row').getBoundingClientRect();
    const c = b.querySelector('.reply-card').getBoundingClientRect();
    return {singleFullWidth: Math.abs(u.width - c.width) < 2,
            belowUser: c.top >= u.bottom - 2};
  });
  return {width: window.innerWidth, turns,
          no_h_overflow: document.documentElement.scrollWidth <= window.innerWidth + 1};
}"""


def main() -> int:
    if not (PKG / "stage1.jsonl").exists():
        print("ERROR: 先运行 selftest.py 生成虚构沙箱（selftest/package）", file=sys.stderr)
        return 1
    VER.mkdir(parents=True, exist_ok=True)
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

        def confirm_modal():
            page.wait_for_selector(".modal-overlay", timeout=4000)
            page.click(".modal .modal-actions button:last-child")
            page.wait_for_selector(".modal-overlay", state="detached", timeout=4000)

        def import_file(input_sel: str, path: Path, expect_modal: bool = False):
            page.set_input_files(input_sel, str(path))
            if expect_modal:
                confirm_modal()

        def wait_toast(substr: str) -> str:
            page.wait_for_function(
                "(s) => [...document.querySelectorAll('.toast')].some(t => t.textContent.includes(s))",
                arg=substr, timeout=8000)
            return ev("[...document.querySelectorAll('.toast')].filter(t => t.textContent.includes("
                      + json.dumps(substr) + ")).map(t => t.textContent).pop()")

        def clear_toasts():
            ev("document.getElementById('toastRoot').textContent = ''")

        def download(btn: str, out: Path):
            with page.expect_download(timeout=8000) as dl:
                page.click(btn)
            dl.value.save_as(str(out))

        def add_issue(side: str, turn: str, typ: str, note: str):
            page.select_option('select[aria-label="问题侧别"]', side)
            page.select_option('select[aria-label="问题轮次"]', turn)
            page.select_option('select[aria-label="问题类型"]', typ)
            page.fill('input[aria-label="问题依据"]', note)
            page.click('.issue-form button.primary')

        def snapshot():
            return json.loads(ev("""JSON.stringify({
              s1: __reviewTool.state.s1, s2: __reviewTool.state.s2,
              locked1: __reviewTool.state.stage1Locked, locked2: __reviewTool.state.stage2Locked,
              view: __reviewTool.state.view})"""))

        # ---------- 1. 阶段一导入与初始隐私 ----------
        import_file("#stage1FileInput", PKG / "stage1.jsonl")
        page.wait_for_function("() => !document.getElementById('stage1Panel').hidden", timeout=6000)
        sha1 = ev("__reviewTool.state.stage1.sha256")
        init = ev("""() => {
          const s = __reviewTool.state;
          return {
            items: s.stage1.items.length,
            no_prefill: Object.values(s.s1).every(r => __reviewTool.itemStatus(r) === 'empty'),
            stage2_disabled: document.getElementById('importStage2Btn').disabled,
            stage2_null: s.stage2 === null,
            guess_options: document.querySelectorAll('#guessUnit option').length,
            persona_names_absent: !__reviewTool.state.stage1.items.some(it =>
              it.turns.some(t => /小窝|柚子|妈妈|姐姐|雏田|钟离/.test(t.left_reply + t.right_reply))),
            body_names_absent: !/小窝|柚子|妈妈|姐姐|雏田|钟离/.test(document.body.innerText),
            lock_disabled: document.getElementById('lockStage1Btn').disabled,
            turn_keys: Object.keys(s.stage1.items[0].turns[0]).sort().join(',')
          };
        }""")
        log["stage1_init"] = init
        assert init["items"] == 4 and init["no_prefill"] and init["stage2_disabled"] \
            and init["stage2_null"] and init["guess_options"] == 0 \
            and init["persona_names_absent"] and init["body_names_absent"] \
            and init["lock_disabled"] and init["turn_keys"] == "left_reply,right_reply,turn,user_text", init

        # ---------- 2. SHA-256 纯函数对齐 ----------
        sha_inputs = ["", "abc", "中文测试：逗号，引号\"", "x" * 1000, "第一行\n第二行\r\n第三行"]
        parity = []
        for t in sha_inputs:
            want = hashlib.sha256(t.encode("utf-8")).hexdigest()
            got = ev("__reviewTool.sha256Hex(" + json.dumps(t) + ")")
            parity.append({"input_len": len(t), "match": got == want})
        assert all(x["match"] for x in parity), parity
        log["sha256_parity"] = parity

        # ---------- 3. 题1：偏好、问题标注、依据必填、删除、撤改 ----------
        page.click('.pref-btn:has-text("左侧更好")')
        page.click('.pref-btn:has-text("左侧更好")')   # 撤销
        assert ev("__reviewTool.state.s1[__reviewTool.state.stage1.itemIds[0]].preference") == ""
        page.click('.pref-btn:has-text("左侧更好")')
        clear_toasts()
        page.click('.issue-form button.primary')        # 无依据添加 → 拒绝
        wait_toast("请填写简短依据")
        assert ev("__reviewTool.state.s1[__reviewTool.state.stage1.itemIds[0]].issues.length") == 0
        add_issue("left", "2", "factual_error", "虚构依据：补写用户未说的细节")
        add_issue("right", "1", "boundary_violation", "虚构依据：违反不建议边界")
        add_issue("left", "1", "other", "临时标注，随后删除")
        assert page.locator(".issue-row").count() == 3
        page.locator(".issue-row").nth(2).locator("button").click()
        assert page.locator(".issue-row").count() == 2
        clean_disabled = ev("""[...document.querySelectorAll('#sideStateRow button')]
          .filter(b => b.textContent.includes('确认该侧无问题')).every(b => b.disabled)""")
        assert clean_disabled  # 两侧都有标注时不能再确认无问题
        page.fill("#notesInput1", NOTE_TEXT)
        log["stage1_item1"] = {"issues": 2, "note_required": True, "delete_ok": True,
                               "clean_blocked_when_issues": clean_disabled}

        # ---------- 4. 题2：确认无问题 + 撤销再确认 ----------
        page.click("#nextBtn1")
        page.click('.pref-btn:has-text("右侧更好")')
        page.locator('#sideStateRow button:has-text("确认该侧无问题")').nth(0).click()
        st = ev("__reviewTool.itemStatus(__reviewTool.state.s1[__reviewTool.state.stage1.itemIds[1]])")
        assert st == "partial"  # 只确认了一侧
        page.locator('#sideStateRow button:has-text("撤销无问题确认")').nth(0).click()
        st = ev("__reviewTool.itemStatus(__reviewTool.state.s1[__reviewTool.state.stage1.itemIds[1]])")
        assert st == "partial"
        page.locator('#sideStateRow button:has-text("确认该侧无问题")').nth(0).click()
        page.locator('#sideStateRow button:has-text("确认该侧无问题")').nth(0).click()
        st = ev("__reviewTool.itemStatus(__reviewTool.state.s1[__reviewTool.state.stage1.itemIds[1]])")
        assert st == "done", st

        # ---------- 5. 题3：单侧标注留未评审；题4：跳过 ----------
        page.click("#nextBtn1")
        page.click('.pref-btn:has-text("持平")')
        add_issue("left", "3", "mechanical_repeat", "虚构依据：重复表态")
        st3 = ev("__reviewTool.itemStatus(__reviewTool.state.s1[__reviewTool.state.stage1.itemIds[2]])")
        assert st3 == "partial"
        page.click("#nextBtn1")
        page.click('.pref-btn:has-text("跳过本题")')
        st4 = ev("__reviewTool.itemStatus(__reviewTool.state.s1[__reviewTool.state.stage1.itemIds[3]])")
        assert st4 == "skipped"
        page.click("#prevBtn1")
        page.click("#nextUnfinishedBtn1")   # 应跳到题3（partial）
        cur = ev("__reviewTool.state.current1")
        assert cur == 2, cur
        log["stage1_states"] = {"item2_done": st == "done", "item3_partial": st3 == "partial",
                                "item4_skipped": st4 == "skipped", "next_unfinished": cur == 2}

        # ---------- 6. 锁定第一阶段（本人确认） ----------
        page.click("#lockStage1Btn")
        page.wait_for_selector(".modal-overlay", timeout=4000)
        modal_text = ev("document.querySelector('.modal-body').textContent")
        assert "未评审" in modal_text and "3" in modal_text, modal_text
        confirm_modal()
        locked = ev("""() => ({
          locked: __reviewTool.state.stage1Locked,
          pref_disabled: [...document.querySelectorAll('.pref-btn')].every(b => b.disabled),
          notes_disabled: document.getElementById('notesInput1').disabled,
          stage2_enabled: !document.getElementById('importStage2Btn').disabled,
          banner: !document.getElementById('lockBanner1').hidden})""")
        assert all(locked.values()), locked
        ev("document.querySelector('.pref-btn').click()")   # 锁定后 DOM 点击无效
        assert ev("__reviewTool.state.s1[__reviewTool.state.stage1.itemIds[0]].preference") == "left"
        log["stage1_lock"] = {**locked, "modal_warned_unreviewed": True,
                              "click_after_lock_ignored": True}
        download("#exportProgressBtn", VER / "progress_stage1.json")

        # ---------- 7. 桌面布局（阶段一） ----------
        clear_toasts()
        ev("window.scrollTo(0, 0)")
        page.wait_for_timeout(200)
        log["layout"] = {"desktop_stage1": ev(LAYOUT1_FN)}
        page.screenshot(path=str(VER / "desktop_stage1.png"), full_page=True)

        # ---------- 8. 阶段二导入：候选可见、无配对与偏好 ----------
        import_file("#stage2FileInput", PKG / "stage2.json")
        page.wait_for_function("() => !document.getElementById('stage2Panel').hidden", timeout=6000)
        s2init = ev("""() => {
          const s = __reviewTool.state;
          const opts = [...document.querySelectorAll('#guessUnit option')].map(o => o.value);
          const body = document.body.innerText;
          return {
            units: s.stage2.units.length, view: s.view,
            stage1_hidden: document.getElementById('stage1Panel').hidden,
            candidates: opts.filter(v => v && v !== 'unknown' && v !== 'skip'),
            has_unknown: opts.includes('unknown'), has_skip: opts.includes('skip'),
            no_s1_ids: !s.stage1.itemIds.some(id => body.includes(id)),
            no_pref_words: !/左侧更好|右侧更好|持平|跳过本题/.test(body)
          };
        }""")
        assert s2init["units"] == 8 and s2init["view"] == 2 and s2init["stage1_hidden"] \
            and s2init["candidates"] == ["nuan", "yui"] and s2init["has_unknown"] \
            and s2init["has_skip"] and s2init["no_s1_ids"] and s2init["no_pref_words"], s2init
        log["stage2_init"] = s2init

        # ---------- 9. 作答（含重复身份、unknown、skip）与注入安全 ----------
        for i, g in enumerate(GUESS_CYCLE):
            page.select_option("#guessUnit", g)
            st = ev("__reviewTool.unitStatus(__reviewTool.state.s2[__reviewTool.state.stage2.unitIds["
                    + str(i) + "]])")
            assert st == ("skipped" if g == "skip" else "done"), (i, st)
            if i < 7:
                page.click("#nextBtn2")
        dup_ok = ev("""() => {
          const gs = Object.values(__reviewTool.state.s2).map(r => r.guess);
          return gs.filter(g => g === 'nuan').length >= 2;
        }""")
        assert dup_ok
        inject_idx = ev("""() => __reviewTool.state.stage2.units.findIndex(u =>
          u.turns.some(t => t.reply.includes('<img src=x')))""")
        assert inject_idx >= 0
        page.locator("#chips2 .chip").nth(inject_idx).click()
        inject = ev("""() => {
          const bodies = [...document.querySelectorAll('#conversation2 .reply-body')];
          const b = bodies.find(x => x.textContent.includes('<img src=x'));
          return {child_element_count: b.childElementCount, text: b.textContent,
                  window_pwned: !!window.__pwned};
        }""")
        raw_reply = ev("__reviewTool.state.stage2.units[" + str(inject_idx) + "].turns[0].reply")
        assert inject["child_element_count"] == 0 and inject["text"] == raw_reply \
            and not inject["window_pwned"], inject
        log["stage2_answers"] = {"cycle": GUESS_CYCLE, "duplicate_identity_allowed": dup_ok,
                                 "injection_safe": inject}

        # ---------- 10. 锁定第二阶段并导出进度与最终结果 ----------
        page.click("#lockStage2Btn")
        confirm_modal()
        assert ev("__reviewTool.state.stage2Locked")
        assert not ev("document.getElementById('exportFinalBtn').disabled")
        ev("""() => { const s = document.getElementById('guessUnit');
              s.value = 'yui'; s.dispatchEvent(new Event('change')); }""")   # 锁定后修改无效
        assert ev("__reviewTool.state.s2[__reviewTool.state.stage2.unitIds[0]].guess") == GUESS_CYCLE[0]
        download("#exportProgressBtn", VER / "progress_stage2.json")
        snap = snapshot()
        download("#exportFinalBtn", VER / "results_final.json")
        log["stage2_lock"] = {"locked": True, "change_after_lock_ignored": True,
                              "final_exported": True}

        # ---------- 11. 错包 / 错评审 / 阶段错配拒绝 ----------
        prog = json.loads((VER / "progress_stage2.json").read_text(encoding="utf-8"))
        other_sha = hashlib.sha256((HERE / "selftest" / "package_other" / "stage1.jsonl")
                                   .read_bytes()).hexdigest()
        bad_fp = json.loads(json.dumps(prog))
        bad_fp["stage1"]["material_sha256"] = other_sha
        (VER / "progress_wrongfp.json").write_text(json.dumps(bad_fp, ensure_ascii=False), encoding="utf-8")
        bad_rid = json.loads(json.dumps(prog))
        bad_rid["reviewer_id"] = "reviewer_2"
        (VER / "progress_wrongrid.json").write_text(json.dumps(bad_rid, ensure_ascii=False), encoding="utf-8")
        clear_toasts()
        import_file("#progressFileInput", VER / "progress_wrongfp.json")
        wait_toast("材料指纹不一致")
        assert snapshot() == snap
        clear_toasts()
        import_file("#progressFileInput", VER / "progress_wrongrid.json")
        wait_toast("评审编号不一致")
        assert snapshot() == snap
        mut = ev("""() => {
          const out = {};
          const base = __reviewTool.buildProgress();
          let o = JSON.parse(JSON.stringify(base)); o.stage1.locked = false;
          try { __reviewTool.validateProgress(o); out.unlock_reject = 'no-error'; }
          catch(e){ out.unlock_reject = e.message; }
          o = JSON.parse(JSON.stringify(base)); o.stage1.items[__reviewTool.state.stage1.itemIds[0]].preference = '';
          try { __reviewTool.validateProgress(o); out.locked_incomplete = 'no-error'; }
          catch(e){ out.locked_incomplete = e.message; }
          o = JSON.parse(JSON.stringify(base)); o.stage2.units[__reviewTool.state.stage2.unitIds[0]].guess = 'mama';
          try { __reviewTool.validateProgress(o); out.bad_guess = 'no-error'; }
          catch(e){ out.bad_guess = e.message; }
          return out;
        }""")
        assert "拒绝导入未锁定" in mut["unlock_reject"] and "未选偏好" in mut["locked_incomplete"] \
            and "候选集" in mut["bad_guess"], mut
        log["rejections"] = {"wrong_fingerprint": True, "wrong_reviewer": True, "mutations": mut}

        # ---------- 12. 坏阶段二材料拒绝 ----------
        sha2_before = ev("__reviewTool.state.stage2.sha256")
        for name, substr in (("bad_stage2.json", "不是本工具的 stage2 材料"),
                             ("bad_stage2_kind.json", "材料性质不一致")):
            clear_toasts()
            import_file("#stage2FileInput", WORK / name)
            wait_toast(substr)
            assert ev("__reviewTool.state.stage2.sha256") == sha2_before
        log["bad_stage2_rejected"] = True

        # ---------- 13. 清空后完整恢复 ----------
        page.click("#clearBtn")
        confirm_modal()
        assert ev("__reviewTool.state.stage1 === null")
        import_file("#stage1FileInput", PKG / "stage1.jsonl")
        page.wait_for_function("() => !document.getElementById('stage1Panel').hidden", timeout=6000)
        import_file("#progressFileInput", VER / "progress_stage1.json")
        page.wait_for_function("() => __reviewTool.state.stage1Locked", timeout=6000)
        import_file("#stage2FileInput", PKG / "stage2.json")
        page.wait_for_function("() => __reviewTool.state.view === 2", timeout=6000)
        import_file("#progressFileInput", VER / "progress_stage2.json", expect_modal=True)
        page.wait_for_function("() => __reviewTool.state.stage2Locked", timeout=6000)
        restored = snapshot()
        assert restored == snap, "进度恢复与快照不一致"
        log["restore"] = {"equals_snapshot": True}

        # ---------- 14. 阶段二未导入时拒绝含阶段二的进度 ----------
        page.click("#clearBtn")
        confirm_modal()
        import_file("#stage1FileInput", PKG / "stage1.jsonl")
        page.wait_for_function("() => !document.getElementById('stage1Panel').hidden", timeout=6000)
        clear_toasts()
        import_file("#progressFileInput", VER / "progress_stage2.json")
        wait_toast("请先导入配套的 stage2.json")
        assert not ev("__reviewTool.state.stage1Locked")
        log["stage_mismatch_rejected"] = True

        # ---------- 15. 坏阶段一材料拒绝 ----------
        for name in ("bad_dup.jsonl", "bad_turns.jsonl", "bad_json.jsonl"):
            clear_toasts()
            import_file("#stage1FileInput", WORK / name)
            page.wait_for_selector(".toast.error", timeout=6000)
            assert ev("__reviewTool.state.stage1.sha256") == sha1, name
        log["bad_stage1_rejected"] = True

        # ---------- 16. 手机宽度布局 ----------
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)
        log["layout"]["mobile_stage1"] = ev(LAYOUT1_FN)
        clear_toasts()
        ev("window.scrollTo(0, 0)")
        page.wait_for_timeout(200)
        page.screenshot(path=str(VER / "mobile_stage1.png"), full_page=True)
        import_file("#progressFileInput", VER / "progress_stage1.json")
        page.wait_for_function("() => __reviewTool.state.stage1Locked", timeout=6000)
        import_file("#stage2FileInput", PKG / "stage2.json")
        page.wait_for_function("() => __reviewTool.state.view === 2", timeout=6000)
        import_file("#progressFileInput", VER / "progress_stage2.json", expect_modal=True)
        page.wait_for_function("() => __reviewTool.state.stage2Locked", timeout=6000)
        page.wait_for_timeout(200)
        log["layout"]["mobile_stage2"] = ev(LAYOUT2_FN)
        clear_toasts()
        ev("window.scrollTo(0, 0)")
        page.wait_for_timeout(200)
        page.screenshot(path=str(VER / "mobile_stage2.png"), full_page=True)
        page.set_viewport_size({"width": 1440, "height": 900})
        page.wait_for_timeout(200)
        log["layout"]["desktop_stage2"] = ev(LAYOUT2_FN)
        page.screenshot(path=str(VER / "desktop_stage2.png"), full_page=True)
        for mode in ("desktop_stage1", "mobile_stage1"):
            m = log["layout"][mode]
            assert m["no_h_overflow"] and len(m["turns"]) == 3, (mode, m)
            assert all(t["sameRow"] and t["equalWidth"] and t["userSpans"] for t in m["turns"]), (mode, m)
        for mode in ("desktop_stage2", "mobile_stage2"):
            m = log["layout"][mode]
            assert m["no_h_overflow"] and len(m["turns"]) == 3, (mode, m)
            assert all(t["singleFullWidth"] and t["belowUser"] for t in m["turns"]), (mode, m)

        log["network"] = {"http_requests": len(http_requests), "urls": http_requests[:10]}
        assert not http_requests, http_requests
        browser.close()

      # ---------- 17. 离线回算闭环：summarize 处理浏览器导出的最终结果 ----------
      cli = subprocess.run(
          [sys.executable, "-X", "utf8", "-B", str(HERE / "summarize.py"),
           "--map", str(PKG / "private" / "answer_map.json"),
           "--results", str(VER / "results_final.json"),
           "--out", str(VER / "summary_browser")],
          capture_output=True, text=True, encoding="utf-8")
      assert cli.returncode == 0, cli.stderr
      summary = json.loads((VER / "summary_browser" / "summary.json").read_text(encoding="utf-8"))
      assert summary["review_status"] == "complete" and summary["reviewer_count"] == 1 \
          and summary["data_kind"] == KIND, summary["review_status"]
      log["summarize_loop"] = {"returncode": 0, "review_status": summary["review_status"],
                               "reviewer_count": summary["reviewer_count"],
                               "preferences_answered": summary["preferences"]["answered_comparisons"],
                               "identity_answered": summary["identity"]["correct"] + summary["identity"]["wrong"]
                               + summary["identity"]["unknown"] + summary["identity"]["skipped"]}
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
    print(json.dumps({"passed": True, "http_requests": len(http_requests),
                      "artifacts": sorted(x.name for x in VER.iterdir() if x.is_file())},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())