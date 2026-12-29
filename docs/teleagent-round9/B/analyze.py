# -*- coding: utf-8 -*-
"""第九轮 B 组 · 六角色表达同质化离线分析（标准库，只读历史 JSONL）。

用法：
  backend/.venv/Scripts/python.exe -X utf8 -B docs/teleagent-round9/B/analyze.py \
      --old <r7.jsonl> --new <r8.jsonl> [--out docs/teleagent-round9/B]

输入为采样时的历史生成记录，不代表当前修补版表现。
公开输出 aggregate.json 只含汇总数字；真实片段与逐条定位只写 <out>/private/。
对齐异常（错位/缺行/重复键/六人不全）明确拒绝，绝不静默去重。
"""
from __future__ import annotations

import argparse
import difflib
import itertools
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

# ---------------------------------------------------------------- 口径常量
MIN_FRAGMENT_CHARS = 6      # 共享片段：归一后总字符数下限
MIN_FRAGMENT_MEANING = 4    # 共享片段：汉字/字母/数字下限
MIN_EDGE_MEANING = 3        # 开头/收尾：有意义字符下限（容纳三字接话）
SHORT_REPLY_MEANING = 12    # 双方均不超过此值 → 正常短答对，单列
HEAVY_ECHO_RATIO = 0.5      # 用户原话覆盖率达到此值 → 重复述/总结倾向
EXPECTED_TURNS = (1, 2, 3)
FOCUS_PAIRS = (("nuan", "sister"), ("nuan", "hinata"), ("mama", "sister"))
FOCUS_LOOKUP = {tuple(sorted(p)): f"{p[0]}__{p[1]}" for p in FOCUS_PAIRS}
# 旧版 plan 中不存在、不可比的字段（按实测结论与数据结构核对）
OLD_INCOMPARABLE_PLAN_FIELDS = ("delivery", "voice")

# 固定套话清单：全部来自生产配置常量（role_card._SHARED、llm_reply 兜底、
# personas.policy_fallback_reply 共享行），不是历史记录原句。
CONFIG_BOILERPLATE = (
    "好，我不打扰。", "嗯，安静一会儿。", "好，回头见。", "那就先聊到这儿。",
    "晚安，好梦。", "嗯，晚安。", "抱歉，刚才我听岔了。", "嗯，我收回刚才那句。",
    "还在两头掂量呢。", "好的，我会注意分寸。", "好，按你刚说的来。", "好的，我听到了。",
    "嗯，我在听。今天不急着解决什么，先陪你停在这里。", "我在。我们接着你刚才说的事情来。",
    "想归想，那点顾虑也一直在。", "啊，刚有点心动，又有点打退堂鼓了。",
    "是挺想的，心里又有点不踏实。", "想是真的，犹豫也是真的。两码事。",
    "嗯……心里还有点犹豫。", "心有所向，也有顾虑。两者并不相悖。",
    "看到你终于等到这个结果，我也替你松了口气。那些坚持都没有白费。",
    "对不起，刚才我的表达让你不舒服了。我会注意，也愿意认真听你说。",
    "明白了，刚才是我理解偏了。现在按你纠正后的事实来。",
)
# 共情套话标记：只统计出现频率，单独成指标，不并入碎片同质化计数
EMPATHY_MARKERS = (
    "我懂", "我理解", "听起来", "我在听", "我在呢", "心疼", "不容易", "辛苦",
    "委屈", "难受", "不急着", "慢慢说", "先陪你", "替你", "两回事", "各归各",
    "也有分量", "不等于", "是真的",
)

_PUNCT_MAP = str.maketrans({
    ",": "，", ".": "。", "．": "。", "!": "！", "?": "？", ";": "；", ":": "：",
    "~": "～", "「": "“", "」": "”", "『": "“", "』": "”", "‘": "“", "’": "”",
    "‥": "…", "─": "—", "-": "—",
})
_MEANING_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")
_SENT_SPLIT = re.compile(r"(?<=[。！？…；])")
_CLAUSE_SPLIT = re.compile(r"[，。！？…；]")
_QUOTE_SPAN = re.compile(r"“[^”]*”")


def norm(text: str) -> str:
    """可复算归一：NFKC → 标点映射 → 去全部空白。引号统一为 “ ”。"""
    if not isinstance(text, str):
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = t.replace("...", "…")  # 先还原省略号，避免 NFKC 展开后被句末标点映射拆碎
    t = t.translate(_PUNCT_MAP)
    t = re.sub(r"\s+", "", t)
    t = t.replace("。。", "。")
    return t


def meaning_len(text: str) -> int:
    return len(_MEANING_RE.findall(text))


def sentences(norm_text: str) -> list[str]:
    return [s for s in _SENT_SPLIT.split(norm_text) if s]


def edges(norm_text: str) -> dict:
    """开头/收尾 = 首句/末句与首分句/末分句；有意义字符不足则记 None。"""
    out = {"open_sent": None, "close_sent": None, "open_clause": None, "close_clause": None}
    ss = sentences(norm_text)
    if ss:
        if meaning_len(ss[0]) >= MIN_EDGE_MEANING:
            out["open_sent"] = ss[0]
        if meaning_len(ss[-1]) >= MIN_EDGE_MEANING:
            out["close_sent"] = ss[-1]
    cs = [c for c in _CLAUSE_SPLIT.split(norm_text) if c]
    if cs:
        if meaning_len(cs[0]) >= MIN_EDGE_MEANING:
            out["open_clause"] = cs[0]
        if meaning_len(cs[-1]) >= MIN_EDGE_MEANING:
            out["close_clause"] = cs[-1]
    return out


def quote_spans(norm_text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in _QUOTE_SPAN.finditer(norm_text)]


def in_quotes(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(s <= start and end <= e for s, e in spans)


def shared_blocks(a: str, b: str) -> list[tuple[int, int, int]]:
    """difflib 匹配块（非重叠、单调），过滤长度与有意义字符下限。"""
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    out = []
    for i, j, size in sm.get_matching_blocks():
        if size >= MIN_FRAGMENT_CHARS and meaning_len(a[i:i + size]) >= MIN_FRAGMENT_MEANING:
            out.append((i, j, size))
    return out


def classify_fragment(frag: str, a: str, b: str, ia: int, ib: int,
                      user_texts: list[str], quotes_a: list, quotes_b: list,
                      catchphrases: set[str]) -> str:
    """碎片分类（互斥，按优先级）：用户原话 > 引用 > 配置套话/口头禅 > 其他。"""
    if any(frag in u for u in user_texts):
        return "user_echo"
    if in_quotes(ia, ia + len(frag), quotes_a) or in_quotes(ib, ib + len(frag), quotes_b):
        return "quoted"
    if any(norm(line) in frag for line in CONFIG_BOILERPLATE) or any(c and c in frag for c in catchphrases):
        return "boilerplate"
    return "internal_other"


def echo_coverage(reply_norm: str, user_texts: list[str]) -> float:
    """回复中有意义字符被用户原话（任一轮）覆盖的比例，位置去重。"""
    total = meaning_len(reply_norm)
    if not total:
        return 0.0
    mask = [False] * len(reply_norm)
    for u in user_texts:
        if not u:
            continue
        sm = difflib.SequenceMatcher(None, reply_norm, u, autojunk=False)
        for i, _j, size in sm.get_matching_blocks():
            if size >= 4:
                for k in range(i, i + size):
                    mask[k] = True
    covered = sum(1 for k, ch in enumerate(reply_norm) if mask[k] and _MEANING_RE.match(ch))
    return covered / total


# ---------------------------------------------------------------- 读取与校验
class Reject(Exception):
    pass


def load_rows(path: Path) -> list[dict]:
    if not path.is_file():
        raise Reject(f"输入文件不存在：{path.name}")
    rows = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            raise Reject(f"{path.name} 第 {lineno} 行不是合法 JSON")
        if not isinstance(obj, dict):
            raise Reject(f"{path.name} 第 {lineno} 行不是对象")
        obj["_line"] = lineno
        rows.append(obj)
    if not rows:
        raise Reject(f"{path.name} 为空")
    return rows


def validate(rows: list[dict], label: str) -> dict:
    """完整性与重复键校验。错误信息只含行号/角色/轮次，不含题号与会话标识。"""
    errors = []
    seen = {}
    groups = defaultdict(dict)
    field_missing = Counter()
    for i, r in enumerate(rows, 1):
        r.setdefault("_line", i)
        pid, cid, turn = r.get("persona_id"), r.get("case_id"), r.get("turn")
        if not isinstance(pid, str) or not isinstance(cid, str) or not isinstance(turn, int):
            errors.append(f"{label} 第 {r['_line']} 行缺少合法 persona_id/case_id/turn")
            continue
        key = (pid, cid, turn)
        if key in seen:
            errors.append(f"{label} 重复键：角色 {pid} 轮次 {turn}（第 {seen[key]} 行与第 {r['_line']} 行），拒绝静默去重")
        seen[key] = r["_line"]
        groups[(cid, turn)][pid] = r
        for f in ("reply", "degraded", "plan", "source_detail", "reply_source"):
            if f not in r:
                field_missing[f] += 1
    cases = sorted({cid for cid, _t in groups})
    if len(cases) != 4:
        errors.append(f"{label} 题目数应为 4，实际 {len(cases)}")
    if len(groups) != 12:
        errors.append(f"{label} 同题轮组应为 12，实际 {len(groups)}")
    personas = sorted({pid for pid, _c, _t in seen})
    if len(personas) != 6:
        errors.append(f"{label} 角色数应为 6，实际 {len(personas)}")
    for (cid, turn), members in groups.items():
        if turn not in EXPECTED_TURNS:
            errors.append(f"{label} 第 {next(iter(members.values()))['_line']} 行轮次异常：{turn}")
        if len(members) != 6 or set(members) != set(personas):
            missing = set(personas) - set(members)
            errors.append(f"{label} 轮次 {turn} 某题六人不全（缺 {len(missing)} 人，行号 "
                          f"{[m['_line'] for m in members.values()]}），拒绝补齐")
        texts = {norm(m.get("user_text", "")) for m in members.values()}
        if len(texts) != 1:
            errors.append(f"{label} 轮次 {turn} 某题六人 user_text 不一致（行号 "
                          f"{[m['_line'] for m in members.values()]}），疑似错位")
    if errors:
        raise Reject("；".join(errors))
    return {"groups": groups, "personas": personas, "cases": cases,
            "field_missing": dict(field_missing)}


def cross_validate(old: dict, new: dict) -> None:
    errors = []
    if set(old["groups"]) != set(new["groups"]):
        errors.append("两版同题轮组集合不一致，无法对齐")
    for key in set(old["groups"]) & set(new["groups"]):
        a = next(iter(old["groups"][key].values()))
        b = next(iter(new["groups"][key].values()))
        if norm(a.get("user_text", "")) != norm(b.get("user_text", "")):
            errors.append(f"轮次 {key[1]} 某题两版 user_text 不一致（旧第 {a['_line']} 行 / 新第 {b['_line']} 行），疑似错位")
    if errors:
        raise Reject("；".join(errors))


# ---------------------------------------------------------------- 配置读取
def load_catchphrases(repo_root: Path) -> dict[str, set[str]]:
    """从 personas.md 读取各角色口头禅（公开配置）。缺失时返回空并如实标注。"""
    path = repo_root / "backend" / "prompts" / "personas.md"
    result: dict[str, set[str]] = defaultdict(set)
    if not path.is_file():
        return {}
    pid = None
    in_cp = False
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^- id:\s*(\S+)", line.strip())
        if m:
            pid = m.group(1)
            in_cp = False
            continue
        if re.match(r"^- catchphrases:", line.strip()):
            in_cp = True
            continue
        if in_cp:
            m = re.match(r"^\s+-\s+(.+)", line)
            if m and pid:
                result[pid].add(norm(m.group(1).strip()))
            elif line.strip().startswith("- "):
                in_cp = False
    return dict(result)


# ---------------------------------------------------------------- 指标
def pair_metrics(ra: dict, rb: dict, user_texts: list[str],
                 catchphrases: dict[str, set[str]]) -> dict:
    a, b = norm(ra.get("reply", "")), norm(rb.get("reply", ""))
    ea, eb = edges(a), edges(b)
    qa, qb = quote_spans(a), quote_spans(b)
    cps = catchphrases.get(ra.get("persona_id"), set()) | catchphrases.get(rb.get("persona_id"), set())
    cats = Counter()
    frags = defaultdict(set)
    head_overlap = 0
    for ia, ib, size in shared_blocks(a, b):
        frag = a[ia:ia + size]
        if ia == 0 and ib == 0:
            head_overlap += 1
            continue  # 句首重叠已由开头指标覆盖，不重复计入内部片段
        cat = classify_fragment(frag, a, b, ia, ib, user_texts, qa, qb, cps)
        cats[cat] += 1
        frags[cat].add(frag)
    short_pair = meaning_len(a) <= SHORT_REPLY_MEANING and meaning_len(b) <= SHORT_REPLY_MEANING
    return {
        "opening_equal": {k: bool(ea[k] and ea[k] == eb[k]) for k in ea},
        "ending_equal": {k: bool(ea[k] and ea[k] == eb[k]) for k in ("close_sent", "close_clause")},
        "categories": dict(cats),
        "distinct": {k: len(v) for k, v in frags.items()},
        "fragments": {k: sorted(v) for k, v in frags.items()},
        "head_overlap_blocks": head_overlap,
        "short_pair": short_pair,
        "echo_a": echo_coverage(a, user_texts),
        "echo_b": echo_coverage(b, user_texts),
        "eligible": comparable(ra) and comparable(rb),
    }


def comparable(r: dict) -> bool:
    """双方均为模型直出：degraded 明确为 False 且 reply_source 与 source_detail.source 均为 llm。
    任一字段缺失 → 不可比（区别于 False）。"""
    if r.get("degraded") is not False:
        return False
    if r.get("reply_source") != "llm":
        return False
    sd = r.get("source_detail")
    if not isinstance(sd, dict) or sd.get("source") != "llm":
        return False
    return bool(norm(r.get("reply", "")))


def empty_metric() -> dict:
    return {"pairs": 0, "pairs_with_any_shared": 0, "opening_sentence_equal": 0, "opening_clause_equal": 0,
            "ending_sentence_equal": 0, "ending_clause_equal": 0,
            "pairs_with_internal_other": 0, "internal_other_distinct": 0,
            "user_echo_distinct": 0, "quoted_distinct": 0, "boilerplate_distinct": 0,
            "short_pairs": 0, "heavy_echo_replies": 0}


def acc_metric(acc: dict, m: dict) -> None:
    acc["pairs"] += 1
    acc["pairs_with_any_shared"] += int(sum(m["distinct"].values()) > 0)
    acc["opening_sentence_equal"] += int(m["opening_equal"]["open_sent"])
    acc["opening_clause_equal"] += int(m["opening_equal"]["open_clause"])
    acc["ending_sentence_equal"] += int(m["ending_equal"]["close_sent"])
    acc["ending_clause_equal"] += int(m["ending_equal"]["close_clause"])
    n_other = m["distinct"].get("internal_other", 0)
    acc["pairs_with_internal_other"] += int(n_other > 0)
    acc["internal_other_distinct"] += n_other
    acc["user_echo_distinct"] += m["distinct"].get("user_echo", 0)
    acc["quoted_distinct"] += m["distinct"].get("quoted", 0)
    acc["boilerplate_distinct"] += m["distinct"].get("boilerplate", 0)
    acc["short_pairs"] += int(m["short_pair"])
    acc["heavy_echo_replies"] += int(m["echo_a"] >= HEAVY_ECHO_RATIO) + int(m["echo_b"] >= HEAVY_ECHO_RATIO)


def rate(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def finalize(acc: dict) -> dict:
    d = acc["pairs"]
    out = dict(acc)
    for k in ("opening_sentence_equal", "opening_clause_equal", "ending_sentence_equal",
              "ending_clause_equal", "pairs_with_internal_other", "pairs_with_any_shared", "short_pairs"):
        out[k + "_rate"] = rate(acc[k], d)
    return out


def plan_of(r: dict) -> dict:
    p = r.get("plan")
    if not isinstance(p, dict):
        return {"_missing": True}
    rf = p.get("response_focus") or {}
    return {"behavior": p.get("behavior"), "move": p.get("move"),
            "reason": p.get("reason"), "delivery": p.get("delivery"),
            "focus_scene": rf.get("scene") if isinstance(rf, dict) else None,
            "focus_text": rf.get("focus") if isinstance(rf, dict) else None,
            "allow_advice": p.get("allow_advice"), "allow_question": p.get("allow_question")}


def analyze_version(rows: list[dict], info: dict, label: str,
                    catchphrases: dict[str, set[str]], detail: list) -> dict:
    groups = info["groups"]
    personas = info["personas"]
    case_users = defaultdict(list)
    for (cid, turn), members in groups.items():
        for r in members.values():
            case_users[cid].append(norm(r.get("user_text", "")))
    case_users = {c: sorted(set(v)) for c, v in case_users.items()}

    overview = Counter()
    rejection = Counter()
    routes = Counter()
    per_persona_template = Counter()
    empathy = Counter()
    empathy_replies = 0
    echo_heavy = 0
    reply_count = 0
    opening_freq = defaultdict(Counter)
    ending_freq = defaultdict(Counter)
    catchphrase_hits = Counter()
    boilerplate_hits = Counter()

    for r in rows:
        overview["rows"] += 1
        deg = r.get("degraded")
        if deg is True:
            overview["degraded_true"] += 1
            per_persona_template[r.get("persona_id")] += 1
        elif deg is False:
            overview["degraded_false"] += 1
        else:
            overview["degraded_missing"] += 1
        overview["source:" + str(r.get("reply_source"))] += 1
        sd = r.get("source_detail") if isinstance(r.get("source_detail"), dict) else {}
        if sd.get("rejection"):
            rejection[str(sd["rejection"])] += 1
        if sd.get("route"):
            routes[str(sd["route"])] += 1
        text = norm(r.get("reply", ""))
        if not text:
            overview["empty_reply"] += 1
            continue
        reply_count += 1
        e = edges(text)
        if e["open_sent"]:
            opening_freq[r.get("persona_id")][e["open_sent"]] += 1
        if e["close_sent"]:
            ending_freq[r.get("persona_id")][e["close_sent"]] += 1
        hit = [m for m in EMPATHY_MARKERS if m in text]
        if hit:
            empathy_replies += 1
            for m in hit:
                empathy[m] += 1
        cid = r.get("case_id")
        if echo_coverage(text, case_users.get(cid, [])) >= HEAVY_ECHO_RATIO:
            echo_heavy += 1
        for cp in catchphrases.get(r.get("persona_id"), set()):
            if cp and cp in text:
                catchphrase_hits[(r.get("persona_id"), cp)] += 1
        for line in CONFIG_BOILERPLATE:
            if norm(line) in text:
                boilerplate_hits[norm(line)] += 1

    cross = empty_metric()
    cross_comp = empty_metric()
    focus = {f"{a}__{b}": empty_metric() for a, b in FOCUS_PAIRS}
    focus_comp = {f"{a}__{b}": empty_metric() for a, b in FOCUS_PAIRS}
    plan_groups = []
    pair_plan_same_move = Counter()
    pair_plan_same_focus = Counter()

    for (cid, turn), members in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        users = case_users[cid]
        plans = {pid: plan_of(r) for pid, r in members.items()}
        behaviors = {p.get("behavior") for p in plans.values()}
        moves = {p.get("move") for p in plans.values()}
        scenes = {p.get("focus_scene") for p in plans.values()}
        plan_groups.append({"turn": turn, "uniform_behavior": len(behaviors) == 1,
                            "uniform_move": len(moves) == 1,
                            "behavior": sorted(b for b in behaviors if b),
                            "moves": sorted(m for m in moves if m)})
        for pa, pb in itertools.combinations(sorted(members), 2):
            ra, rb = members[pa], members[pb]
            m = pair_metrics(ra, rb, users, catchphrases)
            acc_metric(cross, m)
            if m["eligible"]:
                acc_metric(cross_comp, m)
            key = FOCUS_LOOKUP.get(tuple(sorted((pa, pb))))
            if key in focus:
                acc_metric(focus[key], m)
                if m["eligible"]:
                    acc_metric(focus_comp[key], m)
            same_move = plans[pa].get("move") == plans[pb].get("move") and plans[pa].get("move")
            same_focus = (plans[pa].get("focus_scene") == plans[pb].get("focus_scene")
                          and plans[pa].get("focus_scene"))
            signal = m["opening_equal"]["open_sent"] or m["distinct"].get("internal_other", 0) > 0
            if signal:
                pair_plan_same_move["same" if same_move else "diff"] += 1
                pair_plan_same_focus["same" if same_focus else "diff"] += 1
            if m["distinct"].get("internal_other") or m["opening_equal"]["open_sent"] or m["ending_equal"]["close_sent"]:
                detail.append({
                    "version": label, "kind": "cross_persona", "case_id": cid, "turn": turn,
                    "persona_a": pa, "persona_b": pb, "line_a": ra["_line"], "line_b": rb["_line"],
                    "opening_equal": m["opening_equal"], "ending_equal": m["ending_equal"],
                    "fragments": m["fragments"], "short_pair": m["short_pair"],
                    "eligible": m["eligible"], "plan_a": plans[pa], "plan_b": plans[pb],
                    "reply_a": ra.get("reply"), "reply_b": rb.get("reply"),
                })

    reuse = empty_metric()
    reuse_comp = empty_metric()
    full_equal = 0
    for pid in personas:
        for cid in info["cases"]:
            seq = [groups[(cid, t)].get(pid) for t in EXPECTED_TURNS]
            if any(r is None for r in seq):
                continue
            users = case_users[cid]
            for ra, rb in itertools.combinations(seq, 2):
                m = pair_metrics(ra, rb, users, catchphrases)
                acc_metric(reuse, m)
                if m["eligible"]:
                    acc_metric(reuse_comp, m)
                if norm(ra.get("reply", "")) == norm(rb.get("reply", "")) and norm(ra.get("reply", "")):
                    full_equal += 1
                if m["distinct"].get("internal_other") or m["opening_equal"]["open_sent"]:
                    detail.append({
                        "version": label, "kind": "cross_turn", "case_id": cid,
                        "turns": [ra.get("turn"), rb.get("turn")], "persona": pid,
                        "line_a": ra["_line"], "line_b": rb["_line"],
                        "opening_equal": m["opening_equal"], "fragments": m["fragments"],
                        "eligible": m["eligible"], "reply_a": ra.get("reply"), "reply_b": rb.get("reply"),
                    })

    fixed_openings = {pid: sum(1 for c in opening_freq[pid].values() if c >= 3) for pid in personas}
    fixed_endings = {pid: sum(1 for c in ending_freq[pid].values() if c >= 3) for pid in personas}
    for pid in personas:
        for text, c in opening_freq[pid].items():
            if c >= 3:
                detail.append({"version": label, "kind": "fixed_opening", "persona": pid,
                               "count": c, "text": text})
        for text, c in ending_freq[pid].items():
            if c >= 3:
                detail.append({"version": label, "kind": "fixed_ending", "persona": pid,
                               "count": c, "text": text})
    for (pid, cp), c in catchphrase_hits.items():
        detail.append({"version": label, "kind": "catchphrase", "persona": pid,
                       "catchphrase": cp, "count": c})
    for line, c in boilerplate_hits.items():
        detail.append({"version": label, "kind": "config_boilerplate", "line": line, "count": c})

    return {
        "label": label,
        "overview": {
            "rows": overview["rows"], "replies_analyzed": reply_count,
            "degraded_true": overview["degraded_true"], "degraded_false": overview["degraded_false"],
            "degraded_missing": overview["degraded_missing"],
            "template_share": rate(overview["degraded_true"], overview["rows"]),
            "empty_reply": overview["empty_reply"],
            "reply_source_counts": {k[7:]: v for k, v in overview.items() if k.startswith("source:")},
            "rejection_reasons": dict(rejection), "routes": dict(routes),
            "template_by_persona": dict(per_persona_template),
            "field_missing": info["field_missing"],
            "heavy_echo_replies": echo_heavy,
            "empathy_marker_replies": empathy_replies,
            "empathy_marker_counts": dict(empathy),
        },
        "cross_persona": {"denominator": cross["pairs"], **finalize(cross)},
        "cross_persona_comparable": {"denominator": cross_comp["pairs"], **finalize(cross_comp),
                                     "note": "双方均为模型直出的可比子集；缺失字段按不可比处理"},
        "focus_pairs": {k: {"denominator": v["pairs"], **finalize(v)} for k, v in focus.items()},
        "focus_pairs_comparable": {k: {"denominator": v["pairs"], **finalize(v)} for k, v in focus_comp.items()},
        "cross_turn_reuse": {"denominator": reuse["pairs"], "full_reply_equal": full_equal, **finalize(reuse)},
        "cross_turn_reuse_comparable": {"denominator": reuse_comp["pairs"], **finalize(reuse_comp)},
        "fixed_patterns": {
            "openings_used_ge3_times": fixed_openings,
            "endings_used_ge3_times": fixed_endings,
            "catchphrase_hit_total": sum(catchphrase_hits.values()),
            "config_boilerplate_hit_total": sum(boilerplate_hits.values()),
        },
        "plan_alignment": {
            "groups": len(plan_groups),
            "uniform_behavior_groups": sum(g["uniform_behavior"] for g in plan_groups),
            "uniform_move_groups": sum(g["uniform_move"] for g in plan_groups),
            "repetition_signal_pairs_by_move": dict(pair_plan_same_move),
            "repetition_signal_pairs_by_focus_scene": dict(pair_plan_same_focus),
            "incomparable_plan_fields": list(OLD_INCOMPARABLE_PLAN_FIELDS) if label == "old" else [],
            "per_group": plan_groups,
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="六角色表达同质化离线分析")
    ap.add_argument("--old", required=True, help="旧版 JSONL（采样记录）")
    ap.add_argument("--new", required=True, help="新版 JSONL（采样记录）")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent), help="输出目录")
    args = ap.parse_args()

    out = Path(args.out)
    priv = out / "private"
    try:
        old_rows = load_rows(Path(args.old))
        new_rows = load_rows(Path(args.new))
        old_info = validate(old_rows, "旧版")
        new_info = validate(new_rows, "新版")
        cross_validate(old_info, new_info)
    except Reject as e:
        print(f"[拒绝] {e}", file=sys.stderr)
        return 2

    repo_root = Path(__file__).resolve().parents[3]
    catchphrases = load_catchphrases(repo_root)
    detail: list[dict] = []
    old_res = analyze_version(old_rows, old_info, "old", catchphrases, detail)
    new_res = analyze_version(new_rows, new_info, "new", catchphrases, detail)

    aggregate = {
        "meta": {
            "tool": "B/analyze.py", "inputs": {"old": Path(args.old).name, "new": Path(args.new).name},
            "rows": {"old": len(old_rows), "new": len(new_rows)},
            "note": "历史记录反映采样时版本，不代表当前修补版表现；本分析不评价角色好坏，不接入线上拦截。",
            "normalization": "NFKC → 省略号还原（...→…，先于标点映射）→ 标点映射（,.!?;:~ 及引号统一）→ 去全部空白 → 。。→。",
            "thresholds": {
                "min_fragment_chars": MIN_FRAGMENT_CHARS, "min_fragment_meaning": MIN_FRAGMENT_MEANING,
                "min_edge_meaning": MIN_EDGE_MEANING, "short_reply_meaning": SHORT_REPLY_MEANING,
                "heavy_echo_ratio": HEAVY_ECHO_RATIO,
            },
            "denominators": "每版 12 个同题轮组 × C(6,2)=15 → 180 对跨角色比较；跨轮复用 6 人 × 4 题 × C(3,2)=3 → 72 对。",
            "fragment_dedup": "difflib 匹配块天然非重叠；同对同串去重后计 distinct；句首(0,0)块不计入内部片段。",
            "categories": "user_echo=用户原话子串（共同事实/复述）；quoted=引号内；boilerplate=配置兜底整句或口头禅；internal_other=其余内部共享片段（同质化信号）。",
            "catchphrases_loaded": bool(catchphrases),
            "limitations": [
                "只能检测字面共享，无法识别同义改写（语义一致不等于表达同质化）。",
                "短答对单列，避免把正常简短回应误判为雷同。",
                "共情标记频率是风格提示，不是质量评分。",
                "plan 对照仅描述共现，不能据此推断因果。",
            ],
        },
        "validation": {"passed": True, "old_groups": len(old_info["groups"]),
                       "new_groups": len(new_info["groups"]),
                       "personas": old_info["personas"]},
        "versions": {"old": old_res, "new": new_res},
    }
    out.mkdir(parents=True, exist_ok=True)
    priv.mkdir(parents=True, exist_ok=True)
    (out / "aggregate.json").write_text(json.dumps(aggregate, ensure_ascii=False, indent=2), encoding="utf-8")
    with (priv / "detail.jsonl").open("w", encoding="utf-8") as f:
        for d in detail:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    print(f"[完成] 对齐校验通过；aggregate.json 已写入 {out / 'aggregate.json'}")
    print(f"[完成] 逐条定位与真实片段 {len(detail)} 条 → {priv / 'detail.jsonl'}（仅本地核查）")
    for label, res in (("old", old_res), ("new", new_res)):
        cp = res["cross_persona"]
        print(f"  {label}: 模板 {res['overview']['degraded_true']}/{res['overview']['rows']}，"
              f"开头相同 {cp['opening_sentence_equal']}/{cp['denominator']}，"
              f"内部共享片段对 {cp['pairs_with_internal_other']}/{cp['denominator']}，"
              f"可比子集 {res['cross_persona_comparable']['denominator']} 对")
    return 0


if __name__ == "__main__":
    sys.exit(main())