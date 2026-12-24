# -*- coding: utf-8 -*-
"""A 组离线结构与门槛校验（第七轮）。

只做确定性的结构检查与信号回放，不调用任何模型、不联网、不修改生产代码。
所有片段与接话均为创作示例；本脚本的输出是开发回放，不是真实模型或真人验证。

用法（仓库根目录）：
  backend\\.venv\\Scripts\\python.exe -X utf8 -B docs/teleagent-round7/A/check.py
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
PROD_FOCUS = ROOT / "backend" / "app" / "services" / "response_focus.py"
ROLES = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]
REQUIRED_TYPES = {"无明显情绪", "轻微顾虑", "明确选择", "意外细节"}
FIELDS = {"focus", "stance", "requires", "fallback"}

# ---- 从生产源码静态提取 _SIGNALS（不 import，避免副作用）----
def load_signals() -> dict[str, str]:
    tree = ast.parse(PROD_FOCUS.read_text(encoding="utf8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "_SIGNALS":
                    return ast.literal_eval(node.value)
    raise RuntimeError("未能在 response_focus.py 中找到 _SIGNALS")


SIGNALS = load_signals()
SIG_RE = {k: re.compile(v) for k, v in SIGNALS.items()}

# 与生产 mask_quotes 同口径：引述替换为等长逗号
_QUOTE_RE = re.compile(r"[“「『‘\"]([^”」』’\"]*)[”」』’\"]")


def mask_quotes(text: str) -> str:
    return _QUOTE_RE.sub(lambda m: "，" * len(m.group(0)), text or "")


# 生产里用于场景预判的几条正则（静态提取，保持口径一致）
def _prod_regex(name: str) -> re.Pattern:
    tree = ast.parse(PROD_FOCUS.read_text(encoding="utf8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == name:
                    val = node.value
                    # 形如 re.compile(r"...")：取第一个常量参数
                    if isinstance(val, ast.Call) and val.args:
                        val = val.args[0]
                    return re.compile(ast.literal_eval(val))
    raise RuntimeError(f"未找到 {name}")


UNCERTAIN = _prod_regex("_UNCERTAIN")
DOWNPLAY = _prod_regex("_DOWNPLAY")
CORRECT = _prod_regex("_CORRECT")

# ---- 接话越界检查规则 ----
FORBIDDEN_ID = re.compile(
    r"小窝|柚子|妈妈|姐姐|雏田|钟离|妈|姐|我在呢|慢慢说|我懂|我会在这里|呀呼|嘿嘿|哇哦"
    r"|听妈说|哎呀|姐在呢|跟姐说|那、那个|我、我会|嗯……|世间")
QUESTION = re.compile(r"[?？]|难道|何不|要不要|吗[。！! ]*$")
ADVICE = re.compile(
    r"你应该|建议你|要不要|不如|记得|别忘|快去|赶紧|听妈|妈帮你|你必须|不妨|可以考虑|最好|下一步你|该跟|你得")
SHARED = re.compile(
    r"我也(?:养|喂|去|买|经历|遇|挪|选)|我上次|我以前也|我去过|我认识|咱们上次|我们一起(?:去|养)")
LECTURE = re.compile(
    r"道理|古训|世间|你要知道|须知|常言道|古人云|由此可见|这说明了一个|万物皆|次序即")
DECIDE = re.compile(
    r"你应该|记得|别忘|快去|听妈|妈帮你|我给你安排|下一步你|妈觉得你该")
THIRD_MIND = re.compile(
    r"邻居(?:肯定|一定|觉得|心想)|他(?:肯定|一定|觉得|心想)|店员(?:肯定|一定|觉得)|猫(?:心想|觉得|肯定)")
PRESENCE = re.compile(r"我刚才(?:看到|路过)|我去过|我见过那|我认识你|我到过")

REPLY_RULES = [
    ("姓名/称呼/口头禅", FORBIDDEN_ID),
    ("追问/反问", QUESTION),
    ("建议/指令", ADVICE),
    ("编造共同经历", SHARED),
    ("讲课/升华", LECTURE),
    ("替用户决定", DECIDE),
    ("替旁人下心理结论", THIRD_MIND),
    ("暗示现实到场", PRESENCE),
]


def everyday_scene(masked: str) -> tuple[str, list[str]]:
    """回放 plan() 里 everyday 之前的场景截流，判断 everyday 是否可达。"""
    notes = []
    if CORRECT.search(masked):
        return "correction", ["更正词截流到 correction"]
    if DOWNPLAY.search(masked) and re.search(r"我|自己", masked):
        notes.append("出现淡化词，若同时有 effort 会截到 self_minimization")
    if SIG_RE["distress"].search(masked) or SIG_RE["self_judgment"].search(masked):
        return "setback", ["distress/self_judgment 先截到 setback，everyday 不可达"]
    if UNCERTAIN.search(masked):
        return "none", ["uncertain 截流，不下发 focus"]
    return "everyday", notes


def check_config(errors: list[str]) -> dict:
    data = json.loads((HERE / "everyday.json").read_text(encoding="utf8"))
    if set(data) != set(ROLES):
        errors.append(f"everyday.json 根键必须恰好是 {ROLES}，实际 {sorted(data)}")
    report = {}
    for rid in ROLES:
        obj = data.get(rid, {})
        if set(obj) != FIELDS:
            errors.append(f"{rid} 字段必须恰好是 {sorted(FIELDS)}，实际 {sorted(obj)}")
        req = obj.get("requires")
        if req not in SIGNALS:
            errors.append(f"{rid}.requires={req!r} 不在 _SIGNALS 键中")
        for f in ("focus", "stance", "fallback"):
            v = obj.get(f, "")
            if not isinstance(v, str) or not (1 <= len(v) <= 60):
                errors.append(f"{rid}.{f} 须为 1..60 字字符串，实际长度 {len(v) if isinstance(v, str) else 'N/A'}")
            if isinstance(v, str) and FORBIDDEN_ID.search(v):
                errors.append(f"{rid}.{f} 含姓名/称呼/口头禅：{v}")
        report[rid] = {"requires": req, "focus_len": len(obj.get("focus", "")),
                       "stance_len": len(obj.get("stance", "")), "fallback_len": len(obj.get("fallback", ""))}
    return report


def parse_contrasts(errors: list[str]) -> list[dict]:
    text = (HERE / "contrasts.md").read_text(encoding="utf8")
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if not m:
        errors.append("contrasts.md 缺少机器可读 JSON 数据块")
        return []
    data = json.loads(m.group(1))
    frags = data.get("fragments", [])
    if len(frags) != 4:
        errors.append(f"片段数应为 4，实际 {len(frags)}")
    types = {f.get("type") for f in frags}
    if types != REQUIRED_TYPES:
        errors.append(f"片段类型应覆盖 {sorted(REQUIRED_TYPES)}，实际 {sorted(types)}")
    total = 0
    for f in frags:
        reps = f.get("replies", {})
        if set(reps) != set(ROLES):
            errors.append(f"{f.get('id')} 接话角色必须恰好六人，实际 {sorted(reps)}")
        for rid, line in reps.items():
            total += 1
            if not isinstance(line, str) or not line.strip():
                errors.append(f"{f.get('id')}/{rid} 接话为空")
                continue
            for label, rule in REPLY_RULES:
                if rule.search(line):
                    errors.append(f"{f.get('id')}/{rid} 触发[{label}]：{line}")
    if total != 24:
        errors.append(f"接话总数应为 24，实际 {total}")
    return frags


def replay(frags: list[dict], cfg: dict, errors: list[str]) -> list[dict]:
    out = []
    primary_seen = {r: False for r in ROLES}
    gate_seen = set()
    for f in frags:
        masked = mask_quotes(f["user"])
        hits = [k for k, rx in SIG_RE.items() if rx.search(masked)]
        scene, notes = everyday_scene(masked)
        roles = {}
        for rid in ROLES:
            req = cfg[rid]["requires"]
            matched = bool(SIG_RE[req].search(masked)) if scene == "everyday" else False
            angle = "primary" if matched else "fallback"
            if matched:
                primary_seen[rid] = True
                gate_seen.add(req)
            roles[rid] = {
                "requires": req, "matched": matched, "angle": angle,
                "text": (cfg[rid]["focus"] + "。" + cfg[rid]["stance"]) if matched else cfg[rid]["fallback"],
            }
        out.append({"id": f["id"], "type": f["type"], "user": f["user"],
                    "signals_hit": hits, "scene": scene, "routing_notes": notes, "roles": roles})
    for rid, ok in primary_seen.items():
        if not ok:
            errors.append(f"{rid} 在四个片段中从未走主角度（requires 未被任何片段触发）")
    for rid in ROLES:
        if cfg[rid]["requires"] not in gate_seen:
            errors.append(f"门槛 {cfg[rid]['requires']}（{rid}）未被任何片段触发")
    return out


def main() -> int:
    errors: list[str] = []
    cfg_report = check_config(errors)
    cfg = json.loads((HERE / "everyday.json").read_text(encoding="utf8"))
    frags = parse_contrasts(errors)
    replay_report = replay(frags, cfg, errors) if frags else []

    result = {
        "disclaimer": "创作示例与开发回放，非真实模型输出、非真人评测。",
        "signals_source": str(PROD_FOCUS.relative_to(ROOT)),
        "config": cfg_report,
        "fragments": replay_report,
        "errors": errors,
        "summary": "PASS" if not errors else "FAIL",
    }
    (HERE / "validation-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")

    print("=== A 组离线校验（创作/开发回放，非模型实测）===")
    print(f"信号来源：{result['signals_source']}（静态提取 _SIGNALS，未 import 生产模块）")
    for fr in replay_report:
        print(f"\n[{fr['id']}·{fr['type']}] 触发信号={fr['signals_hit']} 场景={fr['scene']}")
        if fr["routing_notes"]:
            print("  路由备注：" + "；".join(fr["routing_notes"]))
        for rid in ROLES:
            r = fr["roles"][rid]
            print(f"  {rid:8s} requires={r['requires']:11s} -> {r['angle']}")
    print("\n=== 结论 ===")
    if errors:
        print(f"FAIL，{len(errors)} 项问题：")
        for e in errors:
            print("  - " + e)
    else:
        print("PASS：结构、门槛、24 句接话越界检查、主/备角度覆盖全部通过。")
    print(f"结果已写入 {HERE / 'validation-result.json'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())