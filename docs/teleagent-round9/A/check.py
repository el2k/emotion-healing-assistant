# -*- coding: utf-8 -*-
"""第九轮 A 组离线校验（仅标准库）。

验证 behavior.json 与 examples.jsonl 的结构、人数、连续轮次、同题一致、
证据片段、重复行与长度；另以软警告列出同题相同开头/结尾/身份词/长 echoes
供人工复查。硬错误退出非零。不同用词不等于人格成功，软警告仅供复查。

全部对话为人工设计样例，不计作模型实测。
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PERSONAS = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]
SCENES = {
    "s1_share": "分享小事",
    "s2_weighing": "想做却有顾虑后明确要办法",
    "s3_vent": "只想倾诉且不希望对方站队",
    "s4_correction": "用户补充事实并纠正理解",
}
FIELDS = ["scene", "turn", "persona_id", "user_text", "reply", "evidence", "difference"]
BEHAVIOR_FIELDS = ["attention", "move", "restraint", "when_asked"]
REPLY_MIN, REPLY_MAX = 8, 120
BEHAVIOR_MAX = 48

NAMES = ["小窝", "柚子", "妈妈", "姐姐", "雏田", "钟离"]
IDENTITY_CHARS = ["妈", "姐"]
CATCHPHRASES = [
    "我在呢", "慢慢说", "我懂", "我会在这里", "呀呼", "嘿嘿", "哇哦",
    "柚子来啦", "柚子在听", "击个掌", "哎呀", "听妈说", "姐在呢", "跟姐说",
    "那、那个", "我、我会", "世间",
]

hard = []
soft = []


def load_behavior():
    path = HERE / "behavior.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        hard.append("behavior.json 无法读取或解析：%s" % exc)
        return {}
    if not isinstance(data, dict):
        hard.append("behavior.json 顶层应为对象")
        return {}
    if set(data) != set(PERSONAS):
        hard.append("behavior.json 顶层角色集合不符：缺 %s 多 %s"
                    % (sorted(set(PERSONAS) - set(data)), sorted(set(data) - set(PERSONAS))))
    for pid in PERSONAS:
        node = data.get(pid)
        if not isinstance(node, dict):
            hard.append("behavior.%s 应为对象" % pid)
            continue
        if set(node) != set(BEHAVIOR_FIELDS):
            hard.append("behavior.%s 字段应恰为 %s，实际 %s"
                        % (pid, BEHAVIOR_FIELDS, sorted(node)))
        for f in BEHAVIOR_FIELDS:
            v = node.get(f)
            if not isinstance(v, str) or not v.strip():
                hard.append("behavior.%s.%s 应为非空字符串" % (pid, f))
            elif len(v) > BEHAVIOR_MAX:
                hard.append("behavior.%s.%s 超 %d 字（%d）" % (pid, f, BEHAVIOR_MAX, len(v)))
    return data


def load_examples():
    path = HERE / "examples.jsonl"
    rows = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        hard.append("examples.jsonl 无法读取：%s" % exc)
        return rows
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError as exc:
            hard.append("examples 第 %d 行 JSON 解析失败：%s" % (i, exc))
            continue
        if not isinstance(obj, dict):
            hard.append("examples 第 %d 行应为对象" % i)
            continue
        obj["_line"] = i
        rows.append(obj)
    return rows


def check_examples(rows):
    if len(rows) != 48:
        hard.append("examples 应为 48 行，实际 %d" % len(rows))
    seen_reply = {}
    seen_key = {}
    scene_user = {}
    groups = {}
    for obj in rows:
        ln = obj.get("_line")
        missing = [f for f in FIELDS if f not in obj]
        if missing:
            hard.append("第 %s 行缺字段 %s" % (ln, missing))
            continue
        scene, turn, pid = obj["scene"], obj["turn"], obj["persona_id"]
        if scene not in SCENES:
            hard.append("第 %s 行 scene 非法：%s" % (ln, scene))
        if pid not in PERSONAS:
            hard.append("第 %s 行 persona_id 非法：%s" % (ln, pid))
        if turn not in (1, 2):
            hard.append("第 %s 行 turn 应为 1 或 2：%s" % (ln, turn))
        for f in ("user_text", "reply", "evidence", "difference"):
            if not isinstance(obj[f], str) or not obj[f].strip():
                hard.append("第 %s 行 %s 应为非空字符串" % (ln, f))
        reply = obj.get("reply", "")
        if isinstance(reply, str):
            if not (REPLY_MIN <= len(reply) <= REPLY_MAX):
                hard.append("第 %s 行 reply 长度 %d 不在 [%d,%d]"
                            % (ln, len(reply), REPLY_MIN, REPLY_MAX))
            if reply in seen_reply:
                hard.append("第 %s 行 reply 与第 %s 行完全重复" % (ln, seen_reply[reply]))
            else:
                seen_reply[reply] = ln
        key = (scene, turn, pid)
        if key in seen_key:
            hard.append("第 %s 行 (scene,turn,persona) 与第 %s 行重复" % (ln, seen_key[key]))
        else:
            seen_key[key] = ln
        if isinstance(obj.get("user_text"), str):
            su = scene_user.setdefault(scene, {})
            if turn in su and su[turn] != obj["user_text"]:
                hard.append("第 %s 行同题 user_text 不一致（scene=%s turn=%s）" % (ln, scene, turn))
            su[turn] = obj["user_text"]
        groups.setdefault((scene, pid), []).append(turn)

    for scene in SCENES:
        if scene not in scene_user:
            hard.append("缺少场景 %s（%s）" % (scene, SCENES[scene]))
            continue
        if set(scene_user[scene]) != {1, 2}:
            hard.append("场景 %s 应含两轮，实际 %s" % (scene, sorted(scene_user[scene])))
        elif scene_user[scene][1] == scene_user[scene][2]:
            hard.append("场景 %s 两轮 user_text 不应相同" % scene)
    for pid in PERSONAS:
        for scene in SCENES:
            turns = sorted(groups.get((scene, pid), []))
            if turns != [1, 2]:
                hard.append("场景 %s 角色 %s 轮次不连续/不全：%s" % (scene, pid, turns))

    for obj in rows:
        ln = obj.get("_line")
        scene, ev = obj.get("scene"), obj.get("evidence", "")
        if not isinstance(ev, str) or not ev:
            continue
        su = scene_user.get(scene, {})
        if not any(ev in su.get(t, "") for t in (1, 2)):
            hard.append("第 %s 行 evidence 不是本场景用户原文连续片段：%r" % (ln, ev))

    soft_review(rows, scene_user)


def soft_review(rows, scene_user):
    by_slot = {}
    for obj in rows:
        if all(f in obj for f in FIELDS):
            by_slot.setdefault((obj["scene"], obj["turn"]), []).append(obj)
    for (scene, turn), objs in sorted(by_slot.items()):
        for label, slicer in (("开头", lambda s: s[:2]), ("结尾", lambda s: s[-2:])):
            bucket = {}
            for o in objs:
                bucket.setdefault(slicer(o["reply"]), []).append(o["persona_id"])
            for frag, pids in bucket.items():
                if len(pids) >= 2:
                    soft.append("同题相同%s %r：%s %s 轮 %s"
                                % (label, frag, scene, turn, ",".join(pids)))
    for obj in rows:
        if "reply" not in obj:
            continue
        ln, reply, pid = obj.get("_line"), obj["reply"], obj.get("persona_id")
        for name in NAMES:
            if name in reply:
                soft.append("第 %s 行 reply 含身份词 %r（%s）" % (ln, name, pid))
        for ch in IDENTITY_CHARS:
            if ch in reply:
                soft.append("第 %s 行 reply 含家人自称字 %r（%s）" % (ln, ch, pid))
        for cp in CATCHPHRASES:
            if cp in reply:
                soft.append("第 %s 行 reply 含口头禅 %r（%s）" % (ln, cp, pid))
        su = scene_user.get(obj.get("scene"), {})
        for t in (1, 2):
            ut = su.get(t, "")
            for n in range(len(ut) - 9):
                frag = ut[n:n + 10]
                if frag in reply:
                    soft.append("第 %s 行 reply 长复述用户原句 %r" % (ln, frag))
                    break


def main():
    load_behavior()
    rows = load_examples()
    if rows:
        check_examples(rows)
    print("=== 第九轮 A 组校验 ===")
    print("硬错误 %d 项，软警告 %d 项。" % (len(hard), len(soft)))
    if hard:
        print("\n[硬错误]")
        for h in hard:
            print("  - " + h)
    if soft:
        print("\n[软警告·供人工复查，不同用词不等于人格成功]")
        for s in soft:
            print("  - " + s)
    if not hard:
        print("\n结构/人数/连续轮次/同题一致/证据片段/重复行/长度：通过。")
    print("提示：全部对话为人工设计样例，不计作模型实测。")
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())