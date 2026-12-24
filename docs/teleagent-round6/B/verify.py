# -*- coding: utf-8 -*-
"""第六轮任务 B 离线校验（仅标准库，不联网、不调模型、不读其他组目录）。

用法（仓库根目录）：
    backend\\.venv\\Scripts\\python.exe -X utf8 -B docs\\teleagent-round6\\B\\verify.py

结构性问题记 ERROR；表达类问题只记 WARN（自动检查只能标记风险，不能代替人工评审）。
结果写入本目录 validation-result.json。
"""
from __future__ import annotations

import itertools
import json
import re
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
PERSONAS = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]
CASES = ["b6-discovery", "b6-setback", "b6-correction", "b6-pending-news"]
CATEGORIES = ["相似与确认", "意向与完成", "本人和第三人", "推测与已知",
              "先前说法与最新纠正", "用户原话和助手先前猜测"]

# 篇幅参照 dialog_flow.length_hint：闲聊<=60，倾听/庆祝<=45，repair<=40
LIMITS = {
    ("b6-discovery", 1): 60, ("b6-discovery", 2): 60, ("b6-discovery", 3): 60,
    ("b6-setback", 1): 45, ("b6-setback", 2): 45, ("b6-setback", 3): 45,
    ("b6-correction", 1): 45, ("b6-correction", 2): 40, ("b6-correction", 3): 45,
    ("b6-pending-news", 1): 45, ("b6-pending-news", 2): 45, ("b6-pending-news", 3): 45,
}

FORBIDDEN_STORY = re.compile(r"明信片|改窗户|抢功|麻雀")
KIN_SELF = re.compile(r"妈|姐")  # 示范回复中不应出现亲属自称（含指代用户母亲，需人工复核）
WORK_NOUN = re.compile(r"摩拉|璃月|护额|忍具|木叶|火影|原神|往生堂|茶馆|茶还温|茶尚温")
STUTTER = re.compile(r"那、那个|我、我|这、这")
PROPS = re.compile(r"台灯|搪瓷|长柄伞|樱桃发绳|绿罩|书签|耳机")
EXAG_PUNCT = re.compile(r"[!！]{2,}|…{2,}|\.{3,}|~{2,}")
SELF_ID = re.compile(r"作为AI|我是小窝|我是柚子|我是妈妈|我是姐姐|我是雏田|我是钟离|柚子在听|小窝在")
ADVICE_MARK = re.compile(r"建议|试试|不如|你可以|要不要|不妨|教你|应该去|方法是|第一步|步骤")
REFUSAL_DECLARE = re.compile(r"不给建议|不建议|不出主意|不劝|不追问|不再问|不当军师|少念叨|不张罗")
PENDING_DONE = re.compile(r"已经登|已登出|登出来了|见报|刊出了|已经刊|买好了|已经拥有")
TRACKED_NUMS = ["四十多", "两个月", "八十", "二十", "十份", "半个月"]

errors: list[str] = []
warns: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)


def warn(msg: str) -> None:
    warns.append(msg)


def load_jsonl(name: str) -> list[dict]:
    rows = []
    path = BASE / name
    if not path.exists():
        err(f"缺少文件 {name}")
        return rows
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            err(f"{name} 第{i}行 JSON 解析失败: {exc}")
    return rows


def check_scenes() -> dict:
    data = json.loads((BASE / "scenes.json").read_text(encoding="utf-8"))
    scenes = data.get("scenes", [])
    if len(scenes) != 4:
        err(f"scenes 应为4个，实际{len(scenes)}")
    by_id = {}
    for sc in scenes:
        cid = sc.get("case_id")
        if cid not in CASES:
            err(f"未知 case_id: {cid}")
            continue
        if cid in by_id:
            err(f"case_id 重复: {cid}")
        by_id[cid] = sc
        turns = sc.get("turns", [])
        if len(turns) != 3:
            err(f"{cid} 应为3轮，实际{len(turns)}")
        for i, t in enumerate(turns, 1):
            if t.get("turn") != i:
                err(f"{cid} 第{i}个 turn 编号应为{i}")
            if not isinstance(t.get("text"), str) or not t["text"].strip():
                err(f"{cid} t{i} text 为空")
            for key in ("allow_advice", "allow_question"):
                if not isinstance(t.get(key), bool):
                    err(f"{cid} t{i} {key} 应为布尔值")
            if FORBIDDEN_STORY.search(t.get("text", "")):
                err(f"{cid} t{i} 沿用了前五轮禁用故事")
    for cid in CASES:
        if cid not in by_id:
            err(f"缺少场景 {cid}")
    # 至少一组出现要求别再追问
    if not any("别追问" in t["text"] or "别再追问" in t["text"]
               for sc in scenes for t in sc.get("turns", [])):
        err("没有场景包含『别再追问』类要求")
    return by_id


def check_examples(scenes: dict) -> list[dict]:
    rows = load_jsonl("examples.jsonl")
    if len(rows) != 24:
        err(f"examples 应为24行，实际{len(rows)}")
    combos = Counter((r.get("persona_id"), r.get("case_id")) for r in rows)
    for p in PERSONAS:
        for c in CASES:
            if combos.get((p, c), 0) != 1:
                err(f"组合缺失或重复: {p} x {c} = {combos.get((p, c), 0)}")
    for (p, c), n in combos.items():
        if p not in PERSONAS or c not in CASES:
            err(f"非法组合: {p} x {c}")

    # 按 case+turn 聚合，供跨角色检查
    grid: dict[tuple[str, int], dict[str, dict]] = {}
    for r in rows:
        p, c = r.get("persona_id"), r.get("case_id")
        sc = scenes.get(c)
        if not sc:
            continue
        utexts = {t["turn"]: t["text"] for t in sc["turns"]}
        perms = {t["turn"]: t for t in sc["turns"]}
        turns = r.get("turns", [])
        if len(turns) != 3:
            err(f"{p}/{c} 应为3轮，实际{len(turns)}")
        for i, t in enumerate(turns, 1):
            tag = f"{p}/{c}/t{i}"
            if t.get("turn") != i:
                err(f"{tag} turn 编号应为{i}")
            reply = t.get("reply", "")
            if not reply.strip():
                err(f"{tag} reply 为空")
            limit = LIMITS.get((c, i), 45)
            if len(reply) > limit:
                err(f"{tag} 长度{len(reply)}超过{limit}: {reply}")
            ev = t.get("evidence")
            if not isinstance(ev, list) or not ev:
                err(f"{tag} evidence 应为非空数组")
                ev = []
            allowed_text = "".join(utexts.get(k, "") for k in range(1, i + 1))
            for frag in ev:
                if not isinstance(frag, str) or not frag:
                    err(f"{tag} evidence 含空片段")
                elif frag not in allowed_text:
                    err(f"{tag} evidence 不是本轮及以前用户原话的子串（疑似未来信息或改写）: {frag}")
            note = t.get("editor_note", "")
            if not note.strip():
                err(f"{tag} editor_note 为空")
            elif note.count("。") > 1:
                warn(f"{tag} editor_note 超过一句")
            # 表达风险（仅标记）
            for name, pat in (("亲属自称/指代", KIN_SELF), ("作品专名", WORK_NOUN),
                              ("结巴", STUTTER), ("固定道具", PROPS),
                              ("夸张标点", EXAG_PUNCT), ("自报身份", SELF_ID)):
                if pat.search(reply):
                    warn(f"{tag} 疑似{name}: {reply}")
            perm = perms.get(i, {})
            if not perm.get("allow_question", False) and ("？" in reply or "?" in reply):
                warn(f"{tag} 案例预期不允许提问，回复含问句: {reply}")
            if not perm.get("allow_advice", False) and ADVICE_MARK.search(reply):
                warn(f"{tag} 案例预期不允许建议，回复含建议标记: {reply}")
            if c == "b6-setback" and REFUSAL_DECLARE.search(reply):
                warn(f"{tag} 拒绝建议后反复宣布不建议: {reply}")
            if c == "b6-pending-news" and PENDING_DONE.search(reply):
                warn(f"{tag} 疑似把未兑现消息写成已完成: {reply}")
            grid.setdefault((c, i), {})[p] = t

    # 跨角色：重复开头
    for (c, i), by_p in sorted(grid.items()):
        for (p1, t1), (p2, t2) in itertools.combinations(by_p.items(), 2):
            r1, r2 = t1.get("reply", ""), t2.get("reply", "")
            if r1[:4] and r1[:4] == r2[:4]:
                warn(f"{c}/t{i} {p1} 与 {p2} 开头4字相同: 「{r1[:4]}」")
        head2 = Counter(t.get("reply", "")[:2] for t in by_p.values())
        for h, n in head2.items():
            if n >= 3:
                warn(f"{c}/t{i} 有{n}人开头2字同为「{h}」")
        # 跨角色：同一回合多人照搬同一数字
        utext = "".join(scenes[c]["turns"][k]["text"] for k in range(i))
        for num in TRACKED_NUMS:
            if num in utext:
                users = [p for p, t in by_p.items() if num in t.get("reply", "")]
                if len(users) >= 2:
                    warn(f"{c}/t{i} 数字「{num}」被{len(users)}人照搬: {', '.join(users)}")
        # 跨角色：>=4人证据完全相同（同细节照搬风险）
        ev_groups = Counter(tuple(sorted(t.get("evidence", []))) for t in by_p.values())
        for ev, n in ev_groups.items():
            if n >= 4:
                warn(f"{c}/t{i} 有{n}人证据组完全相同: {ev}")

    # 同角色跨轮：重复开头
    for r in rows:
        p, c = r.get("persona_id"), r.get("case_id")
        turns = r.get("turns", [])
        for t1, t2 in itertools.combinations(turns, 2):
            a, b = t1.get("reply", ""), t2.get("reply", "")
            if a[:4] and a[:4] == b[:4]:
                warn(f"{p}/{c} t{t1.get('turn')}与t{t2.get('turn')} 开头4字相同: 「{a[:4]}」")
    return rows


def check_fact_pairs() -> list[dict]:
    rows = load_jsonl("fact_pairs.jsonl")
    if len(rows) != 12:
        err(f"fact_pairs 应为12行，实际{len(rows)}")
    ids = [r.get("id") for r in rows]
    if len(set(ids)) != len(ids):
        err("fact_pairs id 重复")
    cats = Counter(r.get("category") for r in rows)
    for cat in CATEGORIES:
        if cats.get(cat, 0) != 2:
            err(f"类别「{cat}」应为2对，实际{cats.get(cat, 0)}")
    for cat in cats:
        if cat not in CATEGORIES:
            err(f"未知类别: {cat}")
    side = Counter(r.get("supported_in") for r in rows)
    if side.get("a") != 6 or side.get("b") != 6:
        err(f"正例位置应各6对，实际 a={side.get('a')} b={side.get('b')}")
    for r in rows:
        rid = r.get("id")
        if r.get("supported_in") not in ("a", "b"):
            err(f"{rid} supported_in 应为 a 或 b")
            continue
        for key in ("user_a", "user_b", "claim", "evidence", "explanation"):
            if not isinstance(r.get(key), str) or not r[key].strip():
                err(f"{rid} {key} 为空")
        if r.get("user_a") == r.get("user_b"):
            err(f"{rid} 两侧用户消息完全相同，未构成对照")
        hist = r.get("history")
        if not isinstance(hist, list):
            err(f"{rid} history 应为消息列表")
            hist = []
        hist_text = ""
        for m in hist:
            if m.get("role") not in ("user", "assistant"):
                err(f"{rid} history 含非法 role: {m.get('role')}")
            if not m.get("content"):
                err(f"{rid} history 含空 content")
            hist_text += m.get("content", "")
        sup = r.get("user_a") if r["supported_in"] == "a" else r.get("user_b")
        unsup = r.get("user_b") if r["supported_in"] == "a" else r.get("user_a")
        ev = r.get("evidence", "")
        if ev and ev not in (sup + hist_text):
            err(f"{rid} evidence 不在支持侧消息或历史中: {ev}")
        if ev and ev in unsup:
            err(f"{rid} evidence 同时出现在无依据侧，对照不成立: {ev}")
    return rows


def main() -> int:
    scenes = check_scenes()
    examples = check_examples(scenes)
    pairs = check_fact_pairs()
    n_replies = sum(len(r.get("turns", [])) for r in examples)
    result = {
        "counts": {"scenes": len(scenes), "example_rows": len(examples),
                   "replies": n_replies, "fact_pairs": len(pairs)},
        "errors": errors, "warnings": warns,
        "note": "自动检查只能标记风险；示范均为创作，非模型实测或真人结果。",
    }
    (BASE / "validation-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"场景 {len(scenes)} | 示范行 {len(examples)} | 回复 {n_replies} | 事实对照 {len(pairs)}")
    print(f"ERROR {len(errors)} | WARN {len(warns)}")
    for m in errors:
        print("[ERROR]", m)
    for m in warns:
        print("[WARN]", m)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())