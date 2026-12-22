#!/usr/bin/env python3
"""离线双盲打包与人工计分工具，仅使用 Python 标准库。"""

import argparse
import json
import re
import secrets
import sys
import tempfile
from pathlib import Path


MASK = "【角色】"
KEY_VERSION = 1


class EvalError(Exception):
    """可向命令行用户展示的输入或状态错误。"""


def load_json(path):
    """读取 UTF-8 JSON；同时兼容带 BOM 的 UTF-8 输入。"""
    source = Path(path)
    try:
        with source.open("r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except FileNotFoundError:
        raise EvalError("文件不存在：{0}".format(source))
    except json.JSONDecodeError as exc:
        raise EvalError(
            "JSON 解析失败：{0}（第 {1} 行，第 {2} 列）".format(
                source, exc.lineno, exc.colno
            )
        )
    except (OSError, UnicodeError) as exc:
        raise EvalError("无法读取 {0}：{1}".format(source, exc))


def write_json(path, data):
    """以 UTF-8 无 BOM 独占创建文件，避免意外覆盖已有评选表或密钥。"""
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except FileExistsError:
        raise EvalError("输出文件已存在，请换一个新路径：{0}".format(target))
    except OSError as exc:
        raise EvalError("无法写入 {0}：{1}".format(target, exc))


def validate_input_rows(data, label):
    """校验输入，以 id 对齐场景，并分别保留两侧的 persona_id。"""
    if not isinstance(data, list) or not data:
        raise EvalError("{0} 必须是非空 JSON 数组".format(label))

    required = ("id", "persona_id", "turns", "replies")
    indexed = {}
    for index, row in enumerate(data):
        location = "{0}[{1}]".format(label, index)
        if not isinstance(row, dict):
            raise EvalError("{0} 必须是对象".format(location))
        missing = [field for field in required if field not in row]
        if missing:
            raise EvalError("{0} 缺少字段：{1}".format(location, "、".join(missing)))

        row_id = row["id"]
        persona_id = row["persona_id"]
        if not isinstance(row_id, str) or not row_id.strip():
            raise EvalError("{0}.id 必须是非空字符串".format(location))
        if not isinstance(persona_id, str) or not persona_id.strip():
            raise EvalError("{0}.persona_id 必须是非空字符串".format(location))

        turns = row["turns"]
        replies = row["replies"]
        if not isinstance(turns, list) or not turns:
            raise EvalError("{0}.turns 必须是非空字符串数组".format(location))
        if any(not isinstance(text, str) or not text.strip() for text in turns):
            raise EvalError("{0}.turns 中的每句话都必须是非空字符串".format(location))
        if not isinstance(replies, list):
            raise EvalError("{0}.replies 必须是字符串数组".format(location))
        if len(replies) != len(turns):
            raise EvalError("{0} 的 replies 数量必须与 turns 相同".format(location))
        if any(not isinstance(text, str) for text in replies):
            raise EvalError("{0}.replies 中的每项都必须是字符串".format(location))

        if row_id in indexed:
            raise EvalError("{0} 存在重复 id：{1}".format(location, row_id))
        indexed[row_id] = row
    return indexed


def parse_aliases(specs, persona_ids):
    """解析可重复的 --name persona_id=显示名；persona_id 本身始终遮罩。"""
    aliases = {persona_id: {persona_id} for persona_id in persona_ids}
    for spec in specs or []:
        if "=" not in spec:
            raise EvalError("--name 格式应为 persona_id=显示名：{0}".format(spec))
        persona_id, alias = spec.split("=", 1)
        persona_id = persona_id.strip()
        alias = alias.strip()
        if not persona_id or not alias:
            raise EvalError("--name 两侧都不能为空：{0}".format(spec))
        if persona_id not in aliases:
            raise EvalError("--name 使用了输入中不存在的 persona_id：{0}".format(persona_id))
        aliases[persona_id].add(alias)
    return aliases


def mask_text(text, aliases):
    """不区分大小写地遮罩所有已知角色名，长名称优先。"""
    masked = text
    for alias in sorted(aliases, key=lambda value: (-len(value), value)):
        masked = re.sub(re.escape(alias), MASK, masked, flags=re.IGNORECASE)
    return masked


def pack_data(left_data, right_data, name_specs=None):
    """生成不含角色身份的评选表，以及单独保存的逐行解盲密钥。"""
    left = validate_input_rows(left_data, "left")
    right = validate_input_rows(right_data, "right")
    if len(left) != len(right):
        raise EvalError("两个输入数组长度必须相同")

    left_keys = set(left)
    right_keys = set(right)
    if left_keys != right_keys:
        only_left = sorted(left_keys - right_keys)
        only_right = sorted(right_keys - left_keys)
        raise EvalError(
            "按 id 对齐失败；仅 left 有 {0}，仅 right 有 {1}".format(
                only_left[:5], only_right[:5]
            )
        )

    persona_ids = {row["persona_id"] for row in left.values()}
    persona_ids.update(row["persona_id"] for row in right.values())
    alias_map = parse_aliases(name_specs, persona_ids)
    all_aliases = set()
    for values in alias_map.values():
        all_aliases.update(values)

    sheet = []
    key_rows = {}
    ordered_ids = sorted(left_keys)
    for position, scenario_id in enumerate(ordered_ids, 1):
        row_id = "r{0:04d}".format(position)
        left_row = left[scenario_id]
        right_row = right[scenario_id]
        if left_row["turns"] != right_row["turns"]:
            raise EvalError("同一 id 的 turns 必须逐字一致：{0}".format(scenario_id))

        swapped = bool(secrets.randbits(1))
        source_a = right_row if swapped else left_row
        source_b = left_row if swapped else right_row
        label_a = "right" if swapped else "left"
        label_b = "left" if swapped else "right"

        turns = [mask_text(text, all_aliases) for text in left_row["turns"]]
        replies_a = [mask_text(text, all_aliases) for text in source_a["replies"]]
        replies_b = [mask_text(text, all_aliases) for text in source_b["replies"]]
        sheet.append(
            {
                "row_id": row_id,
                "id": scenario_id,
                "turns": turns,
                "A": replies_a,
                "B": replies_b,
                "vote": "",
                "notes": "",
            }
        )
        key_rows[row_id] = {
            "id": scenario_id,
            "A": {"source": label_a, "persona_id": source_a["persona_id"]},
            "B": {"source": label_b, "persona_id": source_b["persona_id"]},
        }

    return sheet, {"version": KEY_VERSION, "rows": key_rows}


def run_pack(args):
    left_data = load_json(args.left)
    right_data = load_json(args.right)
    sheet, key = pack_data(left_data, right_data, args.names)
    if Path(args.sheet).resolve() == Path(args.key).resolve():
        raise EvalError("评选表与密钥必须使用不同路径")
    write_json(args.sheet, sheet)
    write_json(args.key, key)
    print("打包完成，共 {0} 组。".format(len(sheet)))
    print("人工评选表：{0}".format(args.sheet))
    print("解盲密钥：{0}（不要提供给评审）".format(args.key))


def normalize_vote(value, location):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise EvalError("{0}.vote 必须是字符串或 null".format(location))
    vote = value.strip()
    if vote.upper() in ("A", "B"):
        return vote.upper()
    if vote.lower() == "tie" or vote == "平":
        return "tie"
    if vote == "":
        return ""
    raise EvalError("{0}.vote 只能为 A、B、tie、平或空字符串".format(location))


def score_data(sheet_data, key_data):
    """依据人工 vote 解盲计分；空票保留为未评，不作质量推断。"""
    if not isinstance(key_data, dict) or key_data.get("version") != KEY_VERSION:
        raise EvalError("密钥格式或版本不正确")
    key_rows = key_data.get("rows")
    if not isinstance(key_rows, dict) or not key_rows:
        raise EvalError("密钥 rows 必须是非空对象")
    if not isinstance(sheet_data, list):
        raise EvalError("评选表必须是 JSON 数组")

    sheet_rows = {}
    for index, row in enumerate(sheet_data):
        location = "sheet[{0}]".format(index)
        if not isinstance(row, dict):
            raise EvalError("{0} 必须是对象".format(location))
        row_id = row.get("row_id")
        if not isinstance(row_id, str) or not row_id:
            raise EvalError("{0}.row_id 必须是非空字符串".format(location))
        if row_id in sheet_rows:
            raise EvalError("评选表存在重复 row_id：{0}".format(row_id))
        sheet_rows[row_id] = row

    if set(sheet_rows) != set(key_rows):
        raise EvalError("评选表 row_id 与密钥不一致，不能计分")

    personas = {}

    def persona_stats(persona_id):
        if persona_id not in personas:
            personas[persona_id] = {"wins": 0, "losses": 0, "ties": 0, "unscored": 0}
        return personas[persona_id]

    for row_id, mapping in key_rows.items():
        if not isinstance(mapping, dict):
            raise EvalError("密钥 {0} 必须是对象".format(row_id))
        for side in ("A", "B"):
            info = mapping.get(side)
            if not isinstance(info, dict) or not isinstance(info.get("persona_id"), str):
                raise EvalError("密钥 {0}.{1} 缺少 persona_id".format(row_id, side))
            persona_stats(info["persona_id"])

    total = len(key_rows)
    scored = 0
    unscored = 0
    ties = 0
    for row_id in sorted(key_rows):
        mapping = key_rows[row_id]
        row = sheet_rows[row_id]
        if row.get("id") != mapping.get("id"):
            raise EvalError("评选表 {0} 的 id 与密钥不一致".format(row_id))
        vote = normalize_vote(row.get("vote", ""), "sheet[{0}]".format(row_id))
        info_a = mapping["A"]
        info_b = mapping["B"]
        persona_a = info_a["persona_id"]
        persona_b = info_b["persona_id"]

        if not vote:
            unscored += 1
            persona_stats(persona_a)["unscored"] += 1
            persona_stats(persona_b)["unscored"] += 1
            continue

        scored += 1
        if vote == "tie":
            ties += 1
            persona_stats(persona_a)["ties"] += 1
            persona_stats(persona_b)["ties"] += 1
            continue

        winner = persona_a if vote == "A" else persona_b
        loser = persona_b if vote == "A" else persona_a
        persona_stats(winner)["wins"] += 1
        persona_stats(loser)["losses"] += 1

    return {
        "total": total,
        "scored": scored,
        "unscored": unscored,
        "ties": ties,
        "personas": {name: personas[name] for name in sorted(personas)},
    }


def run_score(args):
    sheet_data = load_json(args.sheet)
    key_data = load_json(args.key)
    summary = score_data(sheet_data, key_data)
    if args.output:
        write_json(args.output, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def run_selftest():
    """用临时的纯虚构样本验证文件流、遮罩、随机映射和四类票数。"""
    left = []
    right = []
    for index in range(1, 5):
        row_id = "demo{0:02d}".format(index)
        turns = ["这是虚构用户第 {0} 组测试。".format(index)]
        left.append(
            {
                "id": row_id,
                "persona_id": "demo_one",
                "turns": turns,
                "replies": ["demo_one／甲角色的虚构回应。"],
            }
        )
        right.append(
            {
                "id": row_id,
                "persona_id": "demo_two",
                "turns": turns,
                "replies": ["demo_two／乙角色的虚构回应。"],
            }
        )

    project_root = Path(__file__).resolve().parents[2]
    temp_root = project_root / ".temp"
    temp_root.mkdir(parents=True, exist_ok=True)
    names = ["demo_one=甲角色", "demo_two=乙角色"]
    with tempfile.TemporaryDirectory(prefix="role-eval-selftest-", dir=str(temp_root)) as tmp:
        temp = Path(tmp)
        left_path = temp / "left.json"
        right_path = temp / "right.json"
        sheet_path = temp / "sheet.json"
        key_path = temp / "key.json"
        reviewed_path = temp / "reviewed.json"
        write_json(left_path, left)
        write_json(right_path, right)

        sheet, key = pack_data(load_json(left_path), load_json(right_path), names)
        write_json(sheet_path, sheet)
        write_json(key_path, key)
        sheet = load_json(sheet_path)
        key = load_json(key_path)

        public_text = json.dumps(sheet, ensure_ascii=False)
        for hidden in ("demo_one", "demo_two", "甲角色", "乙角色", "persona_id"):
            assert hidden not in public_text, "评选表泄露了角色身份：{0}".format(hidden)
        assert len(sheet) == 4 and all(row["vote"] == "" for row in sheet)

        # 虚构投票仅用于验证胜、负、平、未评四种分支，不是角色评测结果。
        for row in sheet:
            mapping = key["rows"][row["row_id"]]
            if row["id"] == "demo01":
                row["vote"] = "A" if mapping["A"]["persona_id"] == "demo_one" else "B"
            elif row["id"] == "demo02":
                row["vote"] = "A" if mapping["A"]["persona_id"] == "demo_two" else "B"
            elif row["id"] == "demo03":
                row["vote"] = "tie"
        write_json(reviewed_path, sheet)
        summary = score_data(load_json(reviewed_path), load_json(key_path))

        assert summary["total"] == 4
        assert summary["scored"] == 3
        assert summary["unscored"] == 1
        assert summary["ties"] == 1
        expected = {"wins": 1, "losses": 1, "ties": 1, "unscored": 1}
        assert summary["personas"]["demo_one"] == expected
        assert summary["personas"]["demo_two"] == expected

        mismatched = [dict(row) for row in right]
        mismatched[0]["id"] = "not-aligned"
        try:
            pack_data(left, mismatched, names)
        except EvalError:
            pass
        else:
            raise AssertionError("未拒绝 id + persona_id 不对齐的输入")

    print("SELFTEST_OK：仅验证离线打包、匿名遮罩与计分逻辑；未执行人工或模型评测。")


def build_parser():
    parser = argparse.ArgumentParser(
        description="角色回复离线双盲打包与人工计分（不调用应用或 LLM）"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    pack_parser = subparsers.add_parser("pack", help="对齐输入并生成匿名评选表和独立密钥")
    pack_parser.add_argument("--left", required=True, help="第一个输入 JSON 数组")
    pack_parser.add_argument("--right", required=True, help="第二个输入 JSON 数组")
    pack_parser.add_argument(
        "--name",
        dest="names",
        action="append",
        default=[],
        metavar="PERSONA_ID=显示名",
        help="需要遮罩的角色显示名或别名；可重复使用",
    )
    pack_parser.add_argument("--sheet", required=True, help="新建人工评选表路径")
    pack_parser.add_argument("--key", required=True, help="新建独立解盲密钥路径")
    pack_parser.set_defaults(handler=run_pack)

    score_parser = subparsers.add_parser("score", help="按人工投票解盲并汇总胜平负")
    score_parser.add_argument("--sheet", required=True, help="已人工填写的评选表")
    score_parser.add_argument("--key", required=True, help="打包时生成的独立密钥")
    score_parser.add_argument("--output", help="可选：新建汇总 JSON 文件")
    score_parser.set_defaults(handler=run_score)

    selftest_parser = subparsers.add_parser("selftest", help="用临时虚构小样自测")
    selftest_parser.set_defaults(handler=lambda args: run_selftest())
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except EvalError as exc:
        print("错误：{0}".format(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
