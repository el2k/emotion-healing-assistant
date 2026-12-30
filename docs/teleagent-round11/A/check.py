"""A 组自检：仅标准库。校验样例与建议的结构与事实约束，不做自然度评分。"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
A = Path(__file__).resolve().parent
FOCUS = ROOT / "backend" / "app" / "services" / "response_focus.json"

PERSONAS = ["nuan", "hinata", "mama", "sister", "yui", "zhongli"]
SCENES = ["motive_absent", "motive_present", "feeling_absent", "feeling_present",
          "witness_other", "good_news_light", "memory_daily", "just_talk"]
PAIRS = [("motive_absent", "motive_present"), ("feeling_absent", "feeling_present")]
FAULTS = {"motive", "trait", "invented_event", "attribution", "pressure", "other"}
FIELDS = ["scene", "persona_id", "user_text", "evidence", "operation", "good", "bad", "fault", "reason"]
# 违规标记检查（非自然度评分）：good 不得靠身份词/口癖/夸张标点区分。
IDENTITY = ["妈", "姐", "柚子", "小窝", "雏田", "钟离", "我在呢", "慢慢说", "我懂",
            "呀呼", "嘿嘿", "哇哦", "击个掌", "那、那个", "我、我会", "世间", "嗯……"]

errors = []
notes = []


def err(msg):
    errors.append(msg)


def sentences(t):
    return [s for s in re.split(r"(?<=[。！？])", t) if s.strip()]


def one_contiguous_edit(a, b):
    """good 与 bad 只在一个连续片段上不同（替换/插入/删除）。"""
    if a == b:
        return False
    n = min(len(a), len(b))
    p = 0
    while p < n and a[p] == b[p]:
        p += 1
    s = 0
    while s < n - p and a[len(a) - 1 - s] == b[len(b) - 1 - s]:
        s += 1
    am = a[p:len(a) - s]
    bm = b[p:len(b) - s]
    return am != bm


def load_cases():
    rows = []
    with open(A / "cases.jsonl", encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append((i, json.loads(line)))
            except json.JSONDecodeError as e:
                err(f"cases.jsonl 第{i}行 JSON 解析失败: {e}")
    return rows


def check_cases(rows):
    if len(rows) != 48:
        err(f"样例总数应为48，实际{len(rows)}")
    by_scene = {}
    for ln, r in rows:
        for k in FIELDS:
            if k not in r:
                err(f"第{ln}行缺字段 {k}")
        if r.get("persona_id") not in PERSONAS:
            err(f"第{ln}行 persona_id 非法: {r.get('persona_id')}")
        if r.get("scene") not in SCENES:
            err(f"第{ln}行 scene 非法: {r.get('scene')}")
        if r.get("fault") not in FAULTS:
            err(f"第{ln}行 fault 非法: {r.get('fault')}")
        for k in ["user_text", "operation", "good", "bad", "reason"]:
            if not isinstance(r.get(k), str) or not r.get(k).strip():
                err(f"第{ln}行 {k} 应为非空字符串")
        ev = r.get("evidence")
        if not isinstance(ev, list) or not ev:
            err(f"第{ln}行 evidence 应为非空列表")
        else:
            for frag in ev:
                if not isinstance(frag, str) or frag not in r.get("user_text", ""):
                    err(f"第{ln}行 evidence 非逐字原文: {frag!r}")
        g, b = r.get("good", ""), r.get("bad", "")
        if not one_contiguous_edit(g, b):
            err(f"第{ln}行 good/bad 非单点连续差异")
        for w in IDENTITY:
            if w in g:
                err(f"第{ln}行 good 含身份词/口癖 {w!r}")
        if "！" in g or "!" in g or "～" in g or "？？" in g or "??" in g:
            err(f"第{ln}行 good 含夸张标点")
        if g.count("？") + g.count("?") > 1:
            err(f"第{ln}行 good 连着追问（问句>1）")
        by_scene.setdefault(r.get("scene"), []).append(r)

    for sc in SCENES:
        rs = by_scene.get(sc, [])
        if len(rs) != 6:
            err(f"场景 {sc} 应6行，实际{len(rs)}")
        ids = [r.get("persona_id") for r in rs]
        if sorted(ids) != sorted(PERSONAS):
            err(f"场景 {sc} 角色覆盖不全或重复: {ids}")
        texts = {r.get("user_text") for r in rs}
        if len(texts) != 1:
            err(f"场景 {sc} 同组原话不一致（{len(texts)}种）")

    for short, long in PAIRS:
        ts = by_scene.get(short, [])
        tl = by_scene.get(long, [])
        if not ts or not tl:
            err(f"最小对照缺失: {short}/{long}")
            continue
        a, b = ts[0]["user_text"], tl[0]["user_text"]
        sa, sb = sentences(a), sentences(b)
        if len(sb) != len(sa) + 1:
            err(f"对照 {short}->{long} 应只差一句，句数 {len(sa)}->{len(sb)}")
            continue
        ok = any(sb[:i] + sb[i + 1:] == sa for i in range(len(sb)))
        if not ok:
            err(f"对照 {short}->{long} 去掉一句后不等于原片段")
        else:
            notes.append(f"最小对照 {short}->{long} 仅增一句，校验通过")

    used = {r.get("fault") for _, r in rows}
    notes.append(f"fault 覆盖: {sorted(used)}（六类{'齐全' if used == FAULTS else '未齐全'}）")


def check_suggestions(focus):
    baseline = json.loads((A.parents[1] / "teleagent-round10/A/attention.json").read_text("utf8"))
    candidate = json.loads((A / "integrated.json").read_text("utf8"))
    with open(A / "suggestions.json", encoding="utf-8") as f:
        sug = json.load(f)
    if set(sug.keys()) != set(PERSONAS):
        err(f"suggestions 键应恰为六ID，实际 {sorted(sug.keys())}")
    for pid in PERSONAS:
        items = sug.get(pid, [])
        if not isinstance(items, list):
            err(f"{pid} 建议应为列表")
            continue
        if len(items) > 2:
            err(f"{pid} 建议超过2项")
        att = {a["cue"]: a["instruction"] for a in focus.get(pid, {}).get("attention", [])}
        for j, it in enumerate(items):
            for k in ["cue", "before", "after", "why", "risk"]:
                if k not in it:
                    err(f"{pid}[{j}] 缺字段 {k}")
            cue = it.get("cue")
            if cue not in att:
                err(f"{pid}[{j}] cue 非已有键: {cue}")
                continue
            previous = {x["cue"]:x["instruction"] for x in baseline[pid]}
            if it.get("before") != previous.get(cue) or att[cue] != previous.get(cue):
                err(f"{pid}[{j}] 定版指令应与第十轮一致")
            if not candidate.get(pid) or candidate[pid] == previous.get(cue):
                err(f"{pid}[{j}] 候选版归档缺失或没有变化")
            aft = it.get("after", "")
            if not isinstance(aft, str) or not (12 <= len(aft) <= 48):
                err(f"{pid}[{j}] after 长度应12-48，实际{len(aft)}")
            if aft == it.get("before"):
                err(f"{pid}[{j}] after 与 before 相同")
            for k in ["why", "risk"]:
                if not isinstance(it.get(k), str) or not it.get(k).strip():
                    err(f"{pid}[{j}] {k} 应为非空字符串")
        notes.append(f"{pid} 建议 {len(items)} 项")


def main():
    if not FOCUS.exists():
        err(f"找不到配置: {FOCUS}")
    focus = json.loads(FOCUS.read_text(encoding="utf-8")) if FOCUS.exists() else {}
    rows = load_cases()
    check_cases(rows)
    if focus:
        check_suggestions(focus)
    print("=== A 组自检 ===")
    for n in notes:
        print("·", n)
    if errors:
        print(f"\nFAIL：{len(errors)} 项")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print("\nPASS：字段/覆盖/同组原话/最小对照/证据逐字/单点差异/候选对应 全部通过")
    sys.exit(0)


if __name__ == "__main__":
    main()
