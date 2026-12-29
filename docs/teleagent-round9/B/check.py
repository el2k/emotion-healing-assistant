# -*- coding: utf-8 -*-
"""第九轮 B 组 · 合成数据自测（原创虚构数据，不引用任何历史记录）。

运行：
  backend/.venv/Scripts/python.exe -X utf8 -B docs/teleagent-round9/B/check.py

覆盖：标点差异、仅复述用户词语、同义但措辞不同、真实配置套话、短句、
模板兜底、错位/缺行/重复键、缺字段与否的区分。并报告方法无法判断的情况。
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze  # noqa: E402

PERSONAS = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]
DATA_DIR = HERE / "private" / "check_data"

# 原创虚构题面（与真实评测题无关）
CASE_USERS = {
    "syn_c1": ["我今天把攒了三个月的画稿投出去了",
               "等回信的时候心里有点没底",
               "其实我更怕别人觉得我不行"],
    "syn_c2": ["楼下新开了家面馆，排队的人特别多",
               "我犹豫要不要去尝尝",
               "算了，今天就想在家待着"],
    "syn_c3": ["同事把做好的方案署了自己的名字",
               "我当场没说什么",
               "现在想想还是有点堵"],
    "syn_c4": ["朋友劝我别太在意别人的看法",
               "我知道他是好意",
               "可那句话我还是记了很久"],
}

RESULTS = []


def record(name, ok, note=""):
    RESULTS.append((name, ok, note))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" · {note}" if note else ""))


def make_row(pid, cid, turn, reply, *, degraded=False, source="llm",
             rejection=None, plan=None, drop=()):
    r = {
        "persona_id": pid, "case_id": cid, "turn": turn,
        "user_text": CASE_USERS[cid][turn - 1],
        "reply": reply, "degraded": degraded,
        "reply_source": source,
        "source_detail": {"source": source, "route": "test", "model": "synthetic",
                          **({"rejection": rejection} if rejection else {})},
        "plan": plan if plan is not None else {
            "behavior": "listen", "move": "reflect", "reason": "emotional_expression",
            "response_focus": {"scene": "遇到困难", "focus": "合成焦点", "matched": True},
            "allow_advice": False, "allow_question": False},
        "session_id": f"syn_{pid}_{cid}", "trace_id": f"syn_{pid}_{cid}_{turn}",
        "status": "ok", "model": "synthetic", "temperature": 0.75,
        "latency_ms": 1, "session_start": turn == 1, "switch": "none",
        "spec_sha256": "syn", "history_before": [], "flow": {},
    }
    for k in drop:
        r.pop(k, None)
    return r


def build_rows():
    """72 行基础集：埋入可预期的同质化/非同质化信号。"""
    rows = []
    for cid in CASE_USERS:
        for turn in (1, 2, 3):
            for pid in PERSONAS:
                reply = f"{pid} 的普通回应，第 {turn} 轮，关于这件事自己的想法。"
                rows.append(make_row(pid, cid, turn, reply))
    idx = {(r["persona_id"], r["case_id"], r["turn"]): r for r in rows}

    # 1) 小窝×雏田：完全相同开头（标点差异写法）
    idx[("nuan", "syn_c1", 1)]["reply"] = "嗯，我听到了。攒了三个月的画稿投出去，这一下心里那点头绪也是真的。"
    idx[("hinata", "syn_c1", 1)]["reply"] = "嗯,我听到了。那份勇气我看见了，心里那点头绪也是真的。"
    # 2) 小窝×姐姐：非句首共享片段（内部同质化信号）
    idx[("sister", "syn_c1", 1)]["reply"] = "先说我的态度，心里那点头绪也是真的，别急着否定自己。"
    # 3) 六人共同复述用户原话（应归 user_echo，不算同质化）
    for pid in PERSONAS:
        if pid not in ("nuan", "hinata", "sister"):
            idx[(pid, "syn_c1", 1)]["reply"] = f"攒了三个月的画稿啊，{pid} 觉得这挺不容易。"
    # 4) 妈妈：配置兜底整句（应归 boilerplate）
    idx[("mama", "syn_c3", 2)]["reply"] = "先停一下。嗯，我在听。今天不急着解决什么，先陪你停在这里。"
    idx[("sister", "syn_c3", 2)]["reply"] = "这事不急。嗯，我在听。今天不急着解决什么，先陪你停在这里。"
    # 5) 短句对（正常短答，不应记开头相同）
    idx[("zhongli", "syn_c2", 3)]["reply"] = "嗯。"
    idx[("yui", "syn_c2", 3)]["reply"] = "好。"
    # 6) 同义但措辞不同（字面法无法识别，记为局限）
    idx[("sister", "syn_c4", 3)]["reply"] = "我替你高兴，这一步迈得漂亮。"
    idx[("zhongli", "syn_c4", 3)]["reply"] = "甚好，容我道一声喜。"
    # 7) 模板兜底（degraded=True，不可比）
    idx[("yui", "syn_c3", 1)].update(make_row(
        "yui", "syn_c3", 1, "嗯，我在听。今天不急着解决什么，先陪你停在这里。",
        degraded=True, source="template_degraded", rejection="advice_not_allowed"))
    # 8) 小窝跨轮复用同一开头 + 一次整句重复
    idx[("nuan", "syn_c1", 2)]["reply"] = "嗯，我听到了。没底的感觉先放着，不用急着要答案。"
    idx[("nuan", "syn_c1", 3)]["reply"] = "嗯，我听到了。没底的感觉先放着，不用急着要答案。"
    # 9) 缺字段与否的区分：一行去掉 degraded，一行保留 False
    idx[("hinata", "syn_c2", 2)].update(make_row("hinata", "syn_c2", 2,
                                                "嗯，我听到了。犹豫也可以先放着。", drop=("degraded",)))
    idx[("hinata", "syn_c2", 2)].pop("degraded", None)
    # 10) 空回复
    idx[("zhongli", "syn_c4", 1)]["reply"] = ""
    return rows


def write_jsonl(rows, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def expect_reject(name, fn, keyword):
    try:
        fn()
    except analyze.Reject as e:
        record(name, keyword in str(e), "已明确拒绝")
        return
    record(name, False, "未拒绝")


def main():
    print("== 单元口径 ==")
    record("标点归一", analyze.norm("嗯，我懂！") == analyze.norm("嗯,我懂!"))
    record("引号归一", analyze.norm("「你好」") == analyze.norm("“你好”"))
    record("短开头不判定", analyze.edges("嗯。")["open_sent"] is None)
    record("三字接话可判定", analyze.edges("嗯，我懂。")["open_sent"] is not None)
    frag_cat = analyze.classify_fragment("攒了三个月的画稿", "x攒了三个月的画稿y", "z攒了三个月的画稿w",
                                         1, 1, [analyze.norm(CASE_USERS["syn_c1"][0])], [], [], set())
    record("用户原话优先归类", frag_cat == "user_echo")
    blocks = analyze.shared_blocks("abcdefgh", "xxabcdefghxx")
    record("最短长度过滤", all(s >= analyze.MIN_FRAGMENT_CHARS for _, _, s in blocks))

    print("== 合成集端到端 ==")
    old_rows = build_rows()
    new_rows = copy.deepcopy(old_rows)
    # 新版制造一处差异：姐姐改口，验证按版本分别统计
    for r in new_rows:
        if (r["persona_id"], r["case_id"], r["turn"]) == ("sister", "syn_c1", 1):
            r["reply"] = "我的看法不一样，这一步你自己说了算。"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    old_path, new_path = DATA_DIR / "syn_old.jsonl", DATA_DIR / "syn_new.jsonl"
    write_jsonl(old_rows, old_path)
    write_jsonl(new_rows, new_path)

    old_info = analyze.validate(old_rows, "合成旧")
    new_info = analyze.validate(new_rows, "合成新")
    analyze.cross_validate(old_info, new_info)
    record("六人×四题×三轮完整", len(old_info["groups"]) == 12 and len(old_info["personas"]) == 6)

    detail = []
    old_res = analyze.analyze_version(old_rows, old_info, "old", {}, detail)
    new_res = analyze.analyze_version(new_rows, new_info, "new", {}, detail)
    cp = old_res["cross_persona"]
    record("跨角色分母 180", cp["denominator"] == 180)
    record("跨轮分母 72", old_res["cross_turn_reuse"]["denominator"] == 72)
    record("相同开头被捕获", cp["opening_sentence_equal"] >= 1)
    record("内部共享片段被捕获", cp["pairs_with_internal_other"] >= 1)
    record("用户复述单列", cp["user_echo_distinct"] >= 1)
    record("配置套话单列", cp["boilerplate_distinct"] >= 1)
    record("短句对单列", cp["short_pairs"] >= 1)
    record("模板占比统计", old_res["overview"]["degraded_true"] == 1
           and old_res["overview"]["template_share"] == round(1 / 72, 4))
    record("拦截原因统计", old_res["overview"]["rejection_reasons"].get("advice_not_allowed") == 1)
    comp = old_res["cross_persona_comparable"]
    record("可比子集剔除模板与缺字段", comp["denominator"] < 180 and comp["denominator"] > 0)
    record("缺字段区别于否", old_res["overview"]["degraded_missing"] == 1
           and old_res["overview"]["degraded_false"] == 70)
    record("空回复计数", old_res["overview"]["empty_reply"] == 1)
    record("跨轮整句复用", old_res["cross_turn_reuse"]["full_reply_equal"] >= 1)
    record("固定开头≥3次", old_res["fixed_patterns"]["openings_used_ge3_times"]["nuan"] >= 1)
    record("新版差异分别统计", new_res["cross_persona"]["opening_sentence_equal"]
           <= cp["opening_sentence_equal"])
    record("逐条定位含真实片段", any(d.get("fragments", {}).get("internal_other") for d in detail))
    record("旧版不可比字段标注", old_res["plan_alignment"]["incomparable_plan_fields"] == ["delivery", "voice"])

    # 同义不同词：字面法不应误报为内部共享
    syn_pair = [d for d in detail if d.get("kind") == "cross_persona"
                and {d.get("persona_a"), d.get("persona_b")} == {"sister", "zhongli"}
                and d.get("case_id") == "syn_c4" and d.get("turn") == 3]
    record("同义不同词不误报", not syn_pair)

    print("== 异常拒绝 ==")
    dup = old_rows + [copy.deepcopy(old_rows[0])]
    expect_reject("重复键拒绝", lambda: analyze.validate(dup, "重复"), "重复键")
    missing = old_rows[1:]
    expect_reject("缺行拒绝", lambda: analyze.validate(missing, "缺行"), "六人不全")
    mis = copy.deepcopy(new_rows)
    mis[0]["user_text"] = "被改错的题面"
    expect_reject("错位拒绝", lambda: analyze.cross_validate(
        old_info, analyze.validate(mis, "错位")), "user_text 不一致")
    bad_turn = copy.deepcopy(old_rows)
    bad_turn[0]["turn"] = 9
    expect_reject("异常轮次拒绝", lambda: analyze.validate(bad_turn, "轮次"), "轮次异常")

    print("== CLI 端到端 ==")
    proc = subprocess.run([sys.executable, "-X", "utf8", "-B", str(HERE / "analyze.py"),
                           "--old", str(old_path), "--new", str(new_path),
                           "--out", str(DATA_DIR / "cli_out")],
                          capture_output=True, text=True, encoding="utf-8")
    record("CLI 退出码 0", proc.returncode == 0, proc.stderr.strip()[:120])
    agg_path = DATA_DIR / "cli_out" / "aggregate.json"
    record("CLI 产出 aggregate", agg_path.is_file())
    if agg_path.is_file():
        agg = json.loads(agg_path.read_text(encoding="utf-8"))
        record("aggregate 无原文字段", "reply_a" not in json.dumps(agg, ensure_ascii=False))
    record("CLI 私有明细产出", (DATA_DIR / "cli_out" / "private" / "detail.jsonl").is_file())
    bad = subprocess.run([sys.executable, "-X", "utf8", "-B", str(HERE / "analyze.py"),
                          "--old", str(old_path), "--new", str(DATA_DIR / "absent.jsonl"),
                          "--out", str(DATA_DIR / "cli_bad")],
                         capture_output=True, text=True, encoding="utf-8")
    record("缺文件明确拒绝", bad.returncode == 2 and "不存在" in bad.stderr)

    print("== 方法无法判断的情况（如实报告） ==")
    print("  - 同义改写/语义一致：字面共享法无法识别，也不应据此判同质化（见合成用例 6）。")
    print("  - 反讽、引用他人话语的语用差异：仅按引号与用户原话粗分类，可能误归。")
    print("  - 回答质量与角色好坏：本工具不做推断，相似度高低不等于优劣。")
    print("  - 共同事实与正常短答：已单列，但阈值（12 字/覆盖率 0.5）是经验口径，边界样本需人工核查。")
    print("  - plan 共现只是相关，不能证明因果；旧版 delivery/voice 缺失不可比。")

    failed = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n合计 {len(RESULTS)} 项，通过 {len(RESULTS) - len(failed)}，失败 {len(failed)}")
    if failed:
        print("失败项：" + "、".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())