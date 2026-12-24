#!/usr/bin/env python3
"""第六轮任务 C：把两版回复 JSONL 打包成两阶段盲评材料。

prepare：严格校验 -> 匿名化 -> 按场景平衡左右 -> 第一阶段匿名配对（stage1.jsonl）
+ 第二阶段重新打散的单侧三轮（stage2.json）-> 私有映射（private/answer_map.json）。

输入 JSONL 与第四轮 prepare_blind.py 完全兼容，每行字段：
persona_id, case_id, turn, user_text, reply, model, temperature, session_id,
session_start, history_before, status, degraded, latency_ms；error 可选。
status 只能是 ok/exception/missing。turn=1 必须 session_start=true 且 history_before=[]；
后续轮 history_before 的 user 消息必须恰好是本场景之前的用户原文。
缺失/异常记录不静默丢弃：材料中以占位文本呈现，事件写入私有采集报告。

评审包只含匿名三轮文本、不透明随机编号、材料指纹与评审所需信息；
版本名、角色答案、顺序映射、种子、模型、路径、延迟、降级状态一律只进私有映射。
不覆盖已有包。支持 --seed 与 --case-ids 场景子集。

运行（仓库根目录 PowerShell）：
  & 'backend\\.venv\\Scripts\\python.exe' -X utf8 -B 'docs/teleagent-round6/C/pack.py' prepare `
      --a A.jsonl --b B.jsonl --label-a verA --label-b verB `
      --model qwen4-max --temperature 0.75 --out docs/teleagent-round6/C/runs/run1
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import re
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
TOOL_ID = "teleagent-round6-C-two-stage-blind"
STATUSES = {"ok", "exception", "missing"}
REQUIRED_FIELDS = [
    "persona_id", "case_id", "turn", "user_text", "reply", "model", "temperature",
    "session_id", "session_start", "history_before", "status", "degraded", "latency_ms",
]
PERSONA_NAMES = {"nuan": "小窝", "yui": "柚子", "mama": "妈妈", "sister": "姐姐",
                 "hinata": "雏田", "zhongli": "钟离"}
MISSING_ABSENT = "[缺失：没有 JSONL 记录]"
MISSING_MARKED = "[缺失：记录标记为 missing]"
EXCEPTION_TEXT = "[异常：未获得完整可评审回复]"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def dump_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                    encoding="utf-8")


def read_jsonl(path: Path) -> list[tuple[int, dict]]:
    rows = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_no} 不是有效 JSON：{exc.msg}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"{path}:{line_no} 必须是 JSON 对象")
        rows.append((line_no, row))
    return rows


def ensure_output(path: Path) -> None:
    resolved = path.resolve()
    if HERE not in resolved.parents:
        raise ValueError("为遵守任务边界，输出必须位于 docs/teleagent-round6/C/ 内")
    if resolved.exists():
        if not resolved.is_dir():
            raise ValueError(f"输出路径不是目录：{resolved}")
        if any(resolved.iterdir()):
            raise FileExistsError(f"拒绝覆盖已有包：{resolved}（请换新目录）")
    else:
        resolved.mkdir(parents=True)


def numeric(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def load_spec(spec_path: Path, case_ids: list[str] | None) -> tuple[dict, dict]:
    """返回（完整 spec，选中子集 spec）。子集外的输入记录在打包时忽略，不算异常。"""
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    personas = spec.get("personas")
    cases = spec.get("cases")
    if not isinstance(personas, list) or not personas or not all(
            isinstance(p, str) and p.strip() for p in personas):
        raise ValueError("spec.personas 必须是非空角色 ID 数组")
    if len(set(personas)) != len(personas):
        raise ValueError("spec.personas 存在重复角色 ID")
    if not isinstance(cases, list) or not cases:
        raise ValueError("spec.cases 必须是非空场景数组")
    seen = set()
    for case in cases:
        cid = case.get("id")
        if not isinstance(cid, str) or not cid.strip() or cid in seen:
            raise ValueError(f"场景 id 非法或重复：{cid!r}")
        seen.add(cid)
        turns = case.get("turns")
        if not isinstance(turns, list) or len(turns) != 3:
            raise ValueError(f"场景 {cid} 必须恰好三轮")
        for i, turn in enumerate(turns, 1):
            if turn.get("turn") != i or not isinstance(turn.get("text"), str) or not turn["text"].strip():
                raise ValueError(f"场景 {cid} 第 {i} 轮 turn/text 非法")
    if case_ids:
        unknown = [c for c in case_ids if c not in seen]
        if unknown:
            raise ValueError(f"--case-ids 含未知场景：{unknown}")
        selected = {"personas": personas, "cases": [c for c in cases if c["id"] in set(case_ids)]}
    else:
        selected = {"personas": personas, "cases": cases}
    return {"personas": personas, "cases": cases}, selected


def validate_records(path: Path, label: str, spec: dict, model: str,
                     temperature: float, full_case_ids: set[str]) -> tuple[dict[tuple, dict], dict]:
    case_map = {case["id"]: case for case in spec["cases"]}
    personas = set(spec["personas"])
    records: dict[tuple, dict] = {}
    errors: list[str] = []
    skipped_out_of_subset = 0
    for line_no, row in read_jsonl(path):
        where = f"{path}:{line_no}"
        missing_fields = [key for key in REQUIRED_FIELDS if key not in row]
        if missing_fields:
            errors.append(f"{where} 缺字段 {missing_fields}")
            continue
        pid, case_id, turn = row["persona_id"], row["case_id"], row["turn"]
        if pid not in personas or case_id not in full_case_ids or type(turn) is not int:
            errors.append(f"{where} 的角色、场景或轮次不在 spec 网格内")
            continue
        if case_id not in case_map:
            skipped_out_of_subset += 1  # 场景子集之外的记录：忽略，不算异常
            continue
        if not 1 <= turn <= 3:
            errors.append(f"{where} turn 必须为 1/2/3")
            continue
        key = (pid, case_id, turn)
        if key in records:
            errors.append(f"{where} 重复记录 {key}")
            continue
        expected_text = case_map[case_id]["turns"][turn - 1]["text"]
        if row["user_text"] != expected_text:
            errors.append(f"{where} user_text 与 spec 不一致")
        if row["model"] != model:
            errors.append(f"{where} model 与两版约定不一致")
        if not numeric(row["temperature"]) or float(row["temperature"]) != temperature:
            errors.append(f"{where} temperature 与两版约定不一致")
        if not isinstance(row["session_id"], str) or not row["session_id"].strip():
            errors.append(f"{where} session_id 必须是非空字符串")
        if type(row["session_start"]) is not bool:
            errors.append(f"{where} session_start 必须是布尔值")
        if not isinstance(row["history_before"], list):
            errors.append(f"{where} history_before 必须是数组")
        else:
            history_users = [item.get("content") for item in row["history_before"]
                             if isinstance(item, dict) and item.get("role") == "user"]
            expected_users = [item["text"] for item in case_map[case_id]["turns"][:turn - 1]]
            if history_users != expected_users:
                errors.append(f"{where} 历史用户消息与当前独立三轮会话不匹配")
        if turn == 1:
            if row["session_start"] is not True or row["history_before"] != []:
                errors.append(f"{where} 第一轮必须是空历史的独立会话起点")
        elif row["session_start"] is not False:
            errors.append(f"{where} 后续轮 session_start 必须为 false")
        if row["status"] not in STATUSES:
            errors.append(f"{where} status 只能为 ok/exception/missing")
        if not isinstance(row["reply"], str):
            errors.append(f"{where} reply 必须是字符串")
        elif row["status"] == "ok" and not row["reply"].strip():
            errors.append(f"{where} status=ok 时 reply 不能为空")
        if type(row["degraded"]) is not bool and not (
                row["status"] in {"exception", "missing"} and row["degraded"] is None):
            errors.append(f"{where} degraded 必须为布尔值；异常/缺失可用 null")
        if row["latency_ms"] is not None and not numeric(row["latency_ms"]):
            errors.append(f"{where} latency_ms 必须是非负有限数值或 null")
        elif numeric(row["latency_ms"]) and row["latency_ms"] < 0:
            errors.append(f"{where} latency_ms 不能为负数")
        clean = dict(row)
        clean["_source_line"] = line_no
        clean["_source_file"] = str(path.resolve())
        clean["_version"] = label
        records[key] = clean

    session_owner: dict[str, tuple] = {}
    for (pid, case_id, turn), row in records.items():
        sid = row.get("session_id")
        if not isinstance(sid, str):
            continue
        owner = (pid, case_id)
        if sid in session_owner and session_owner[sid] != owner:
            errors.append(f"{label} 的会话 {sid} 被多个角色/场景复用")
        session_owner[sid] = owner
    for pid in sorted(personas):
        for case_id in sorted(case_map):
            present = [records[(pid, case_id, turn)] for turn in (1, 2, 3)
                       if (pid, case_id, turn) in records]
            if present and len({row.get("session_id") for row in present}) != 1:
                errors.append(f"{label}/{pid}/{case_id} 的三轮不是同一独立会话")
    if errors:
        raise ValueError("输入校验失败：\n - " + "\n - ".join(errors))
    report = {"label": label, "source_file": str(path.resolve()),
              "source_sha256": sha256_file(path), "actual_records": len(records),
              "expected_records": len(personas) * len(case_map) * 3,
              "skipped_out_of_subset": skipped_out_of_subset}
    return records, report


class Redactor:
    def __init__(self, config_path: Path, dynamic_terms: list[str]):
        config = json.loads(config_path.read_text(encoding="utf-8"))
        self.placeholder = config.get("placeholder", "[已隐去]")
        terms = config["terms"] + [term for term in dynamic_terms if term]
        self.terms = sorted(set(terms), key=lambda item: (-len(item), item.lower()))
        keys = config["metadata_key_pattern"]
        self.metadata_re = re.compile(
            r"(?i)(?<![A-Za-z0-9_])(?:\"?(?:" + keys + r")\"?)\s*[:=]\s*"
            r"(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s,，;；|｜]+)")

    def redact(self, text: str) -> tuple[str, int]:
        result = text
        count = 0
        for term in self.terms:
            result, hits = re.subn(re.escape(term), self.placeholder, result, flags=re.I)
            count += hits
        result, hits = self.metadata_re.subn(self.placeholder, result)
        count += hits
        for term in self.terms:
            if re.search(re.escape(term), result, flags=re.I):
                raise ValueError(f"匿名化后仍检出标识：{term}")
        if self.metadata_re.search(result):
            raise ValueError("匿名化后仍检出键值型运行元数据")
        return result, count

    def scan(self, text: str) -> str | None:
        for term in self.terms:
            if re.search(re.escape(term), text, flags=re.I):
                return term
        if self.metadata_re.search(text):
            return "键值型运行元数据"
        return None


def opaque_ids(rng: random.Random, prefix: str, count: int) -> list[str]:
    ids: set[str] = set()
    while len(ids) < count:
        ids.add(prefix + "".join(rng.choice("0123456789abcdef") for _ in range(12)))
    return sorted(ids)  # 排序只决定发放顺序，与身份无关；随后整体打乱


def reviewer_instructions(data_kind: str) -> str:
    return f"""两阶段对话盲评说明
====================

材料性质：{data_kind}。只根据匿名编号评审，不打开 private/，不尝试解盲。

第一阶段（stage1.jsonl）：版本偏好比较
1. 每题是同一角色、同一场景的完整三轮，左右两侧为匿名回复。先读完三轮再选偏好：
   左侧更好 / 右侧更好 / 持平 / 跳过本题。跳过是明确放弃，不等于持平，也不等于未评。
2. 发现问题时逐条标注：所属侧（左/右）、轮次（1/2/3）、类型、简短依据。
   次数由标注自动计算，不需要手工填数。
3. 某一侧确认没有问题时，点「确认该侧无问题」。未标注又未确认＝未评审，两者严格区分。
4. 全部题目选定偏好后，点「锁定第一阶段」，本人确认后进入第二阶段。锁定后答案不可修改。

第二阶段（stage2.json）：角色身份辨识
5. 所有单侧完整三轮已重新打散并换用新编号，与第一阶段的配对和偏好无关。
6. 每条单独猜身份，候选名单此时才可见；分不清选「无法判断」，明确放弃选「跳过」。
   同一身份可以多次出现，不受第一阶段答案约束。
7. 全部作答后锁定第二阶段，再「导出最终结果」交给汇总人。

通用：
- 页面完全本地离线，不联网、不写浏览器存储。中途离开请「导出进度」，
  回来先导入同一份材料再「导入进度」；指纹、编号、阶段都会校验。
- 请独立完成，不与他人协商，不查看对方评分。允许存在多种好答案，不按固定句式评分。
- 虚构自测材料会显示橙色标识，其结果不是真人评审结论。
"""


def build_package(*, spec_path: Path, a_path: Path, b_path: Path, label_a: str,
                  label_b: str, model: str, temperature: float, out: Path, seed: int,
                  redactions_path: Path, data_kind: str,
                  case_ids: list[str] | None = None) -> dict:
    if label_a == label_b:
        raise ValueError("两个内部版本标签必须不同")
    if not model.strip():
        raise ValueError("model 不能为空")
    if not math.isfinite(temperature):
        raise ValueError("temperature 必须为有限数值")
    full_spec, spec = load_spec(spec_path, case_ids)
    full_case_ids = {c["id"] for c in full_spec["cases"]}
    ensure_output(out)
    a_records, a_report = validate_records(a_path, label_a, spec, model, temperature, full_case_ids)
    b_records, b_report = validate_records(b_path, label_b, spec, model, temperature, full_case_ids)
    a_sessions = {row["session_id"] for row in a_records.values()}
    b_sessions = {row["session_id"] for row in b_records.values()}
    overlap = sorted(a_sessions & b_sessions)
    if overlap:
        raise ValueError(f"两版必须分别从独立空会话开始，检出复用 session_id：{overlap}")

    session_terms = sorted(a_sessions | b_sessions)
    redactor = Redactor(redactions_path, [model, label_a, label_b] + session_terms)
    for case in spec["cases"]:
        for turn in case["turns"]:
            leak = redactor.scan(turn["text"])
            if leak:
                raise ValueError(f"用户原话含身份/元数据标识（{case['id']} 第{turn['turn']}轮：{leak}），"
                                 "请修改题面；用户原话不做脱敏")

    rng1 = random.Random(seed)
    rng2 = random.Random(seed + 1)
    # 按场景平衡左右：每个场景内版本 A 居左次数为 floor(n/2) 或 ceil(n/2)，奇数差<=1。
    pair_keys: list[tuple[str, str, bool]] = []
    balance_per_case: dict[str, dict] = {}
    for case in spec["cases"]:
        pids = list(spec["personas"])
        rng1.shuffle(pids)
        n = len(pids)
        swaps = [False] * (n // 2) + [True] * (n - n // 2)
        rng1.shuffle(swaps)
        left_a = sum(1 for s in swaps if not s)
        balance_per_case[case["id"]] = {"pairs": n, "version_a_left": left_a,
                                        "version_a_right": n - left_a,
                                        "abs_diff": abs(left_a - (n - left_a))}
        for pid, swap in zip(pids, swaps):
            pair_keys.append((pid, case["id"], swap))
    rng1.shuffle(pair_keys)
    item_ids = opaque_ids(rng1, "s1_", len(pair_keys))
    rng1.shuffle(item_ids)

    material_rows = []
    answer_items = []
    collection_events = []
    affected: dict[str, list[str]] = {}
    for (pid, case_id, swap), item_id in zip(pair_keys, item_ids):
        left_label, right_label = (label_b, label_a) if swap else (label_a, label_b)
        left_records, right_records = (b_records, a_records) if swap else (a_records, b_records)
        case = next(c for c in spec["cases"] if c["id"] == case_id)
        material_turns = []
        answer_turns = []
        for turn_index, turn_spec in enumerate(case["turns"], 1):
            key = (pid, case_id, turn_index)
            material_turn = {"turn": turn_index, "user_text": turn_spec["text"]}
            answer_turn = {"turn": turn_index}
            for side, version, source in (("left", left_label, left_records),
                                          ("right", right_label, right_records)):
                row = source.get(key)
                if row is None:
                    status, reply = "missing", MISSING_ABSENT
                    source_line, original_hash = None, None
                    anonymous_hash = sha256_text(reply)
                    degraded, latency, error, redaction_count = None, None, None, 0
                    session_id = None
                    collection_events.append({"version": version, "persona_id": pid,
                                              "case_id": case_id, "turn": turn_index,
                                              "kind": "missing", "detail": "absent_jsonl_record"})
                    affected.setdefault(item_id, []).append(f"{side}/turn{turn_index}:missing_absent")
                else:
                    status = row["status"]
                    source_line = row["_source_line"]
                    original_hash = sha256_text(row["reply"])
                    error = row.get("error")
                    degraded, latency = row["degraded"], row["latency_ms"]
                    session_id = row.get("session_id")
                    if status == "ok":
                        reply, redaction_count = redactor.redact(row["reply"])
                        if degraded is True:
                            collection_events.append({"version": version, "persona_id": pid,
                                                      "case_id": case_id, "turn": turn_index,
                                                      "kind": "degraded", "detail": "fallback"})
                            affected.setdefault(item_id, []).append(
                                f"{side}/turn{turn_index}:degraded_fallback")
                    elif status == "exception":
                        reply, redaction_count = EXCEPTION_TEXT, 0
                        collection_events.append({"version": version, "persona_id": pid,
                                                  "case_id": case_id, "turn": turn_index,
                                                  "kind": "exception", "detail": error})
                        affected.setdefault(item_id, []).append(f"{side}/turn{turn_index}:exception")
                    else:
                        reply, redaction_count = MISSING_MARKED, 0
                        collection_events.append({"version": version, "persona_id": pid,
                                                  "case_id": case_id, "turn": turn_index,
                                                  "kind": "missing", "detail": "explicit_missing_record"})
                        affected.setdefault(item_id, []).append(f"{side}/turn{turn_index}:missing_marked")
                    anonymous_hash = sha256_text(reply)
                material_turn[f"{side}_reply"] = reply
                answer_turn[side] = {
                    "version": version, "status": status, "source_line": source_line,
                    "source_sha256": original_hash, "anonymous_sha256": anonymous_hash,
                    "degraded": degraded, "latency_ms": latency, "error": error,
                    "redaction_count": redaction_count, "session_id": session_id,
                }
            material_turns.append(material_turn)
            answer_turns.append(answer_turn)
        material_rows.append({"item_id": item_id, "data_kind": data_kind, "turns": material_turns})
        answer_items.append({"item_id": item_id, "persona_id": pid, "case_id": case_id,
                             "sides": {"left": left_label, "right": right_label},
                             "turns": answer_turns})

    # 第二阶段：每个单侧完整三轮成为独立单元，重新打乱、换新编号，不带任何配对信息。
    unit_sources = []
    for item in answer_items:
        material = next(m for m in material_rows if m["item_id"] == item["item_id"])
        for side in ("left", "right"):
            unit_sources.append({
                "item_id": item["item_id"], "side": side,
                "persona_id": item["persona_id"], "case_id": item["case_id"],
                "version": item["sides"][side],
                "turns": [{"turn": t["turn"], "user_text": t["user_text"],
                           "reply": t[f"{side}_reply"]} for t in material["turns"]],
            })
    rng2.shuffle(unit_sources)
    unit_ids = opaque_ids(rng2, "s2_", len(unit_sources))
    rng2.shuffle(unit_ids)
    stage2_units = [{"unit_id": uid, "turns": src["turns"]}
                    for uid, src in zip(unit_ids, unit_sources)]
    unit_map = [{"unit_id": uid, "item_id": src["item_id"], "side": src["side"],
                 "persona_id": src["persona_id"], "case_id": src["case_id"],
                 "version": src["version"]} for uid, src in zip(unit_ids, unit_sources)]
    stage2_obj = {"schema_version": 1, "tool": TOOL_ID, "data_kind": data_kind,
                  "personas": [{"id": pid, "name": PERSONA_NAMES.get(pid, pid)}
                               for pid in spec["personas"]],
                  "units": stage2_units}

    stage1_text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in material_rows)
    stage2_text = json.dumps(stage2_obj, ensure_ascii=False, indent=2) + "\n"
    # 交付前硬闸：匿名正文不得残留任何已知标识或元数据键。
    # stage2 的 personas 候选块是评审所需信息（第二阶段可见），单独按结构校验，不参与标识扫描。
    leak = redactor.scan(stage1_text)
    if leak:
        raise ValueError(f"stage1 匿名材料仍检出标识：{leak}")
    leak = redactor.scan(json.dumps(stage2_units, ensure_ascii=False))
    if leak:
        raise ValueError(f"stage2 匿名正文仍检出标识：{leak}")
    if stage2_obj["personas"] != [{"id": pid, "name": PERSONA_NAMES.get(pid, pid)}
                                  for pid in spec["personas"]]:
        raise ValueError("stage2 候选名单与 spec 角色不一致")
    for key in ("persona_id", "case_id", "session_id", "source_line", "latency",
                "degraded", "temperature", "\"model\"", "\"sides\"", "\"version\"",
                "\"seed\"", str(HERE)):
        if key in stage1_text:
            raise ValueError(f"stage1 含禁止字段/路径：{key}")
    for key in ("item_id", "persona_id", "case_id", "session_id", "source_line",
                "latency", "degraded", "temperature", "\"model\"", "\"side\"",
                "\"version\"", "\"seed\"", str(HERE)):
        if key in stage2_text:
            raise ValueError(f"stage2 含禁止字段/路径：{key}")

    (out / "stage1.jsonl").write_text(stage1_text, encoding="utf-8")
    (out / "stage2.json").write_text(stage2_text, encoding="utf-8")
    shutil.copyfile(HERE / "index.html", out / "index.html")
    (out / "INSTRUCTIONS.txt").write_text(reviewer_instructions(data_kind), encoding="utf-8")
    private_dir = out / "private"
    private_dir.mkdir()

    expected_turns = len(spec["personas"]) * len(spec["cases"]) * 3
    collection = {
        "expected_records_per_version": expected_turns,
        "versions": {label_a: a_report, label_b: b_report},
        "same_model": model, "same_temperature": temperature,
        "independent_empty_session_validation": "passed_for_present_records",
        "session_ids_disjoint_between_versions": True,
        "events": collection_events,
        "degraded_count": sum(e["kind"] == "degraded" for e in collection_events),
        "exception_count": sum(e["kind"] == "exception" for e in collection_events),
        "missing_count": sum(e["kind"] == "missing" for e in collection_events),
        "complete": not collection_events and a_report["actual_records"] == expected_turns
                    and b_report["actual_records"] == expected_turns,
    }
    answers = {
        "schema_version": 1, "tool": TOOL_ID,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "data_kind": data_kind, "seed": seed,
        "randomization": "Random(seed)：场景内平衡左右+全局打乱+s1 编号；Random(seed+1)：s2 单元打乱+编号",
        "model": model, "temperature": temperature,
        "spec_path": str(spec_path.resolve()), "cases_sha256": sha256_file(spec_path),
        "personas": spec["personas"], "case_ids": [c["id"] for c in spec["cases"]],
        "source_files": {label_a: str(a_path.resolve()), label_b: str(b_path.resolve())},
        "source_sha256": {label_a: sha256_file(a_path), label_b: sha256_file(b_path)},
        "redactions_path": str(redactions_path.resolve()),
        "redactions_sha256": sha256_file(redactions_path),
        "stage1_sha256": sha256_text(stage1_text), "stage2_sha256": sha256_text(stage2_text),
        "balance": {"per_case": balance_per_case,
                    "rule": "每个场景内版本A居左/居右次数差不超过1"},
        "affected_item_ids": sorted(affected), "affected_reasons": affected,
        "items": answer_items, "units": unit_map, "collection_summary": {
            "complete": collection["complete"],
            "degraded_count": collection["degraded_count"],
            "exception_count": collection["exception_count"],
            "missing_count": collection["missing_count"],
        },
    }
    dump_json(private_dir / "answer_map.json", answers)
    dump_json(private_dir / "collection_report.json", collection)
    return {"out": out, "answers": answers, "collection": collection,
            "material_rows": material_rows, "stage2_obj": stage2_obj,
            "redactor": redactor}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare", help="导入两版回复 JSONL，生成两阶段盲评包")
    prep.add_argument("--a", type=Path, required=True)
    prep.add_argument("--b", type=Path, required=True)
    prep.add_argument("--label-a", required=True)
    prep.add_argument("--label-b", required=True)
    prep.add_argument("--model", required=True)
    prep.add_argument("--temperature", type=float, required=True)
    prep.add_argument("--cases", type=Path, default=HERE / "private" / "holdout.json")
    prep.add_argument("--case-ids", default="", help="逗号分隔的场景子集；缺省为全部")
    prep.add_argument("--redactions", type=Path, default=HERE / "redactions.json")
    prep.add_argument("--out", type=Path, required=True)
    prep.add_argument("--seed", type=int, default=20261223)
    prep.add_argument("--data-kind", default="real_replies_unverified")
    args = parser.parse_args()
    try:
        case_ids = [c.strip() for c in args.case_ids.split(",") if c.strip()] or None
        prepared = build_package(
            spec_path=args.cases.resolve(), a_path=args.a.resolve(), b_path=args.b.resolve(),
            label_a=args.label_a, label_b=args.label_b, model=args.model,
            temperature=args.temperature, out=args.out.resolve(), seed=args.seed,
            redactions_path=args.redactions.resolve(), data_kind=args.data_kind,
            case_ids=case_ids)
        collection = prepared["collection"]
        print(json.dumps({"out": str(args.out.resolve()),
                          "pairs": len(prepared["material_rows"]),
                          "stage2_units": len(prepared["stage2_obj"]["units"]),
                          "collection": {"complete": collection["complete"],
                                         "degraded": collection["degraded_count"],
                                         "exceptions": collection["exception_count"],
                                         "missing": collection["missing_count"]}},
                         ensure_ascii=False, indent=2))
        return 0 if collection["complete"] else 2
    except (OSError, ValueError, AssertionError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
