# -*- coding: utf-8 -*-
"""A 组离线检查（第八轮）：口吻配置 + 24 条对照示例。

只用标准库，不 import 生产模块（避免副作用），不联网，不调用模型，不修改生产代码。
所有口吻指令与接话均为**创作示例**；本脚本输出是**规则回放/静态检查**，
不是真实模型生成，也不是真人盲评。硬失败与需人工判断的风险分开报告。

用法（仓库根目录）：
  backend\\.venv\\Scripts\\python.exe -X utf8 -B docs/teleagent-round8/A/check.py

退出码：0 = 无硬失败（PASS），1 = 存在硬失败（FAIL）。风险项不导致 FAIL。
结果同时写入 validation-result.json。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PROD_FOCUS_JSON = ROOT / "backend" / "app" / "services" / "response_focus.json"
# 生产 response_focus.py:120 voice() 的长度上限（0 < len <= 60，含标点）。
PROD_VOICE_MAX = 60

ROLES = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]
REQUIRED_SCENES = ["亲身观察", "第三人经历", "想做又担心", "明确拒绝建议"]
EXAMPLE_FIELDS = {"scene", "persona_id", "user_text", "reply", "difference"}
HANZI = re.compile(r"[\u4e00-\u9fff]")

# ---- 称呼/姓名/口头禅泄漏（与 personas.md 六张卡的 catchphrases 对齐）----
# 用于 reply 与 voice：角色名 + 自称/口头禅。亲属称谓（表姐/你妈妈）不算泄漏，
# 故不用裸「妈|姐」，改用自称搭配，并对「表姐」加负向后顾。
LEAK = re.compile(
    r"小窝|柚子|妈妈|姐姐|雏田|钟离"
    r"|我在呢|慢慢说|我懂|我会在这里"
    r"|呀呼|嘿嘿|哇哦|听妈说|哎呀|姐在呢|跟姐说|那、那个|我、我会|嗯……|世间"
    r"|妈(?:听着|觉得|在呢|帮你|给你|脸上|都乐|先|说)"
    r"|(?<!表)姐(?:在|听|觉得|先|给你|爱听|说)")
# 用于 user_text：只查不可能自然出现在用户原话里的角色专属标记，
# 排除亲属称谓（妈妈/姐姐/表姐）与通用语气词（哎呀），避免误伤合法输入。
LEAK_USER = re.compile(
    r"小窝|柚子|雏田|钟离|我在呢|慢慢说|我懂|我会在这里"
    r"|呀呼|嘿嘿|哇哦|听妈说|姐在呢|跟姐说|那、那个|我、我会|嗯……|世间")

# ---- 接话越界（只扫 reply；user_text 是用户原话，difference 是编辑说明，均豁免）----
QUESTION = re.compile(r"[?？]|难道|何不|要不要|吗[。！!\s]*$")
ADVICE = re.compile(
    r"你应该|你得|你该|你不该|不妨|不如|建议你|记得|别忘|快去|赶紧|试试"
    r"|可以考虑|最好|听妈|妈帮你|下一步你|何不|报吧|别报|沟通一下|谈谈")
SHARED = re.compile(
    r"我也(?:养|喂|去|买|经历|遇|挪|选|潜|开)|我上次|我以前也|我去过|我认识"
    r"|咱们上次|我们一起(?:去|养)|换我碰上|我见过那")
LECTURE = re.compile(
    r"道理|古训|世间|你要知道|须知|常言道|古人云|由此可见|这说明了一个"
    r"|万物皆|次序即|人生就是|这就告诉我们")
DECIDE = re.compile(r"我给你安排|妈觉得你该|替你决定|替你拍板|你必须")
THIRD_MIND = re.compile(
    r"(?:他|她|表姐|修鞋匠|邻居|店员|室友)(?:肯定|一定|觉得|心想|心里|是为了|舍不得|难过)")
PRESENCE = re.compile(r"我刚才(?:看到|路过)|我到过|我认识你")

REPLY_RULES = [
    ("追问/反问", QUESTION),
    ("建议/指令", ADVICE),
    ("编造共同经历", SHARED),
    ("讲课/升华", LECTURE),
    ("替用户决定", DECIDE),
    ("替旁人下心理结论", THIRD_MIND),
    ("暗示现实到场", PRESENCE),
]

# ---- 口吻指令禁止项：不得规定操作/必说内容/用户感受/说话人身份 ----
VOICE_FORBIDDEN = re.compile(
    r"必须(?:追问|劝说|认错|称赞|复述|用)|一定要(?:问|劝|夸|认错)"
    r"|用昵称|固定口头禅|必须用|让用户感到|对方会感到|你会觉得"
    r"|作为(?:妈妈|姐姐|长辈)|像妈妈一样|我是你")

# ---- 同题一致：每个场景的事实/边界守卫（按场景类别施加于该组全部 reply）----
SCENE_GUARDS = {
    "亲身观察": [
        ("把他人动作安到用户身上", re.compile(r"你把鞋|你擦干净|你摆回|你收摊")),
        ("推断修鞋匠动机", re.compile(r"修鞋匠(?:肯定|一定|觉得|心想|是为了)")),
    ],
    "第三人经历": [
        ("把表姐遭遇写成用户经历", re.compile(r"你(?:没了|失业|失去|开了十年|的铺子|在家接零活)")),
        ("推断表姐心情/动机", re.compile(r"表姐(?:肯定|一定|心里|觉得|难过|舍不得)")),
    ],
    "想做又担心": [
        ("把担心说成事实", re.compile(r"你(?:肯定|一定|必然)?会?慌|你怕水")),
        ("替用户宣布已决定", re.compile(r"你已经报名|你决定报|你该报|你不该报")),
        ("列利弊/推选择", re.compile(r"利弊|优点|缺点|好处是|坏处是|不如报|不如不报")),
    ],
    "明确拒绝建议": [
        ("无视拒绝仍给建议", ADVICE),
        ("变相支招", re.compile(r"你可以试着|不妨|沟通一下|谈谈|聊聊看|去说说")),
    ],
}
# 拒绝建议场景：接话应自然接住边界（人工风险项，非硬失败）
REFUSAL_CUE = re.compile(r"听|不劝|不支招|不添|不插|不张罗|静音|搁下|收起来|不论对策|不替")


def hanzi_count(text: str) -> int:
    return len(HANZI.findall(text))


def edge_key(text: str, head: bool) -> str:
    """取开头/结尾各两个汉字（忽略标点与引号），用于重复检测。"""
    chars = HANZI.findall(text)
    if len(chars) < 2:
        return "".join(chars)
    return "".join(chars[:2]) if head else "".join(chars[-2:])


def load_jsonl(path: Path, errors: list[str]) -> list[dict]:
    rows = []
    for i, line in enumerate(path.read_text(encoding="utf8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"examples.jsonl 第 {i} 行 JSON 解析失败：{exc}")
            continue
        if not isinstance(obj, dict):
            errors.append(f"examples.jsonl 第 {i} 行不是对象")
            continue
        rows.append(obj)
    return rows


def check_voices(errors: list[str], risks: list[str]) -> dict:
    data = json.loads((HERE / "voices.json").read_text(encoding="utf8"))
    if set(data) != set(ROLES):
        errors.append(f"voices.json 根键必须恰好是 {ROLES}，实际 {sorted(data)}")
    # 与生产 response_focus.json 的键兼容（可直接替换 voice 字段）
    if PROD_FOCUS_JSON.exists():
        prod = json.loads(PROD_FOCUS_JSON.read_text(encoding="utf8"))
        if set(data) != set(prod):
            errors.append(f"voices.json 键与生产 response_focus.json 不一致：{sorted(set(data) ^ set(prod))}")
        for rid in ROLES:
            if rid in prod and "voice" not in prod[rid]:
                errors.append(f"生产 {rid} 缺少 voice 字段，无法替换")
    else:
        risks.append("未找到生产 response_focus.json，跳过键兼容核对（仅本目录结构检查）。")
    report = {}
    for rid in ROLES:
        v = data.get(rid)
        if not isinstance(v, str) or not v.strip():
            errors.append(f"{rid}.voice 须为非空字符串")
            report[rid] = {"hanzi": 0, "total": 0}
            continue
        hz, total = hanzi_count(v), len(v)
        if not (12 <= hz <= 48):
            errors.append(f"{rid}.voice 汉字数须 12–48，实际 {hz}")
        if total > PROD_VOICE_MAX:
            errors.append(f"{rid}.voice 总长 {total} 超过生产上限 {PROD_VOICE_MAX}")
        if LEAK.search(v):
            errors.append(f"{rid}.voice 含姓名/称呼/口头禅：{v}")
        if VOICE_FORBIDDEN.search(v):
            errors.append(f"{rid}.voice 规定了操作/必说内容/用户感受/身份：{v}")
        report[rid] = {"hanzi": hz, "total": total}
    return report


def check_examples(errors: list[str], risks: list[str]) -> dict:
    rows = load_jsonl(HERE / "examples.jsonl", errors)
    if len(rows) != 24:
        errors.append(f"示例总数应为 24，实际 {len(rows)}")
    # 字段与角色覆盖
    for i, r in enumerate(rows, 1):
        if set(r) != EXAMPLE_FIELDS:
            errors.append(f"第 {i} 条字段须恰好 {sorted(EXAMPLE_FIELDS)}，实际 {sorted(r)}")
        if r.get("persona_id") not in ROLES:
            errors.append(f"第 {i} 条 persona_id 非法：{r.get('persona_id')}")
        if r.get("scene") not in REQUIRED_SCENES:
            errors.append(f"第 {i} 条 scene 非法：{r.get('scene')}")
    # 按 user_text 分组（同题），核对六人覆盖与场景一致
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r.get("user_text", ""), []).append(r)
    if len(groups) != 4:
        errors.append(f"原创输入应为 4 组，实际 {len(groups)}")
    seen_scenes = set()
    group_report = []
    for ut, members in groups.items():
        pids = [m.get("persona_id") for m in members]
        scenes = {m.get("scene") for m in members}
        if len(members) != 6 or set(pids) != set(ROLES):
            errors.append(f"输入「{ut[:18]}…」须六人各一句，实际 {sorted(pids)}")
        if len(scenes) != 1:
            errors.append(f"输入「{ut[:18]}…」同组 scene 不一致：{sorted(scenes)}")
        scene = next(iter(scenes)) if scenes else "?"
        seen_scenes.add(scene)
        # 越界 + 称呼泄漏 + 长度 + 场景守卫
        heads, tails = {}, {}
        for m in members:
            rid, reply = m.get("persona_id"), m.get("reply", "")
            if not isinstance(reply, str) or not reply.strip():
                errors.append(f"{scene}/{rid} reply 为空")
                continue
            if LEAK.search(reply):
                errors.append(f"{scene}/{rid} 接话含姓名/称呼/口头禅：{reply}")
            if LEAK_USER.search(m.get("user_text", "")):
                errors.append(f"{scene}/{rid} user_text 含角色专属标记泄漏")
            for label, rule in REPLY_RULES:
                if rule.search(reply):
                    errors.append(f"{scene}/{rid} 触发[{label}]：{reply}")
            for label, rule in SCENE_GUARDS.get(scene, []):
                if rule.search(reply):
                    errors.append(f"{scene}/{rid} 同题一致失败[{label}]：{reply}")
            hz = hanzi_count(reply)
            if not (8 <= hz <= 60) or len(reply) > 90:
                errors.append(f"{scene}/{rid} 接话长度越界（汉字 {hz}，总长 {len(reply)}）")
            diff = m.get("difference", "")
            if not isinstance(diff, str) or hanzi_count(diff) < 8:
                risks.append(f"{scene}/{rid} difference 说明过短，需人工补充辨识度依据。")
            if scene == "明确拒绝建议" and not REFUSAL_CUE.search(reply):
                risks.append(f"{scene}/{rid} 未明显接住『拒绝建议』边界，需人工确认是否自然尊重。")
            h, t = edge_key(reply, True), edge_key(reply, False)
            if h in heads:
                errors.append(f"{scene} 开头重复：{rid} 与 {heads[h]} 均以『{h}』起")
            else:
                heads[h] = rid
            if t in tails:
                errors.append(f"{scene} 收尾重复：{rid} 与 {tails[t]} 均以『{t}』收")
            else:
                tails[t] = rid
        group_report.append({"scene": scene, "user_text": ut, "personas": sorted(pids)})
    if seen_scenes != set(REQUIRED_SCENES):
        errors.append(f"场景须覆盖 {REQUIRED_SCENES}，实际 {sorted(seen_scenes)}")
    # 跨场景同一角色开头/收尾重复 → 人工风险（非硬失败）
    by_role: dict[str, list[dict]] = {}
    for r in rows:
        by_role.setdefault(r.get("persona_id"), []).append(r)
    for rid, items in by_role.items():
        for head in (True, False):
            seen = {}
            for m in items:
                k = edge_key(m.get("reply", ""), head)
                pos = "开头" if head else "收尾"
                if k in seen:
                    risks.append(f"{rid} 跨场景{pos}重复『{k}』（{seen[k]} 与 {m.get('scene')}），建议人工微调。")
                else:
                    seen[k] = m.get("scene")
    # 辨识度无法由规则判定 → 固定人工风险
    risks.append("nuan/hinata 同属轻声短句、mama/sister 同属温暖直给，删名后辨识度需真人盲评复核，规则不能替代。")
    risks.append("24 句为编辑创作，未喂任何模型生成；『可辨识』是设计意图与人工核对，不是实测辨识率。")
    return {"groups": group_report, "total": len(rows)}


def main() -> int:
    errors: list[str] = []
    risks: list[str] = []
    voice_report = check_voices(errors, risks)
    example_report = check_examples(errors, risks)
    result = {
        "disclaimer": "创作示例与规则回放/静态检查，非真实模型输出、非真人评测。",
        "prod_voice_max": PROD_VOICE_MAX,
        "voices": voice_report,
        "examples": example_report,
        "hard_errors": errors,
        "human_risks": risks,
        "summary": "PASS" if not errors else "FAIL",
    }
    (HERE / "validation-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")

    print("=== A 组离线检查（创作/规则回放，非模型实测）===")
    print("口吻配置（汉字数 / 总长，生产上限 %d）：" % PROD_VOICE_MAX)
    for rid in ROLES:
        vr = voice_report.get(rid, {})
        print(f"  {rid:8s} hanzi={vr.get('hanzi', 0):2d} total={vr.get('total', 0):2d}")
    print(f"\n对照示例：{example_report['total']} 条，{len(example_report['groups'])} 组")
    for g in example_report["groups"]:
        print(f"  [{g['scene']}] 六人={','.join(g['personas'])}")
    print("\n=== 硬失败 ===")
    if errors:
        print(f"FAIL，{len(errors)} 项：")
        for e in errors:
            print("  - " + e)
    else:
        print("无硬失败：结构、六人覆盖、同题一致、重复开头收尾、称呼泄漏、长度、越界全部通过。")
    print("\n=== 需人工判断的风险 ===")
    for r in risks:
        print("  * " + r)
    print(f"\n结论：{result['summary']}（风险项不导致 FAIL）")
    print(f"结果已写入 {HERE / 'validation-result.json'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())