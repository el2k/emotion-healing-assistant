"""Round 5 task A: offline candidate validation and isolated rule preview.

Run from the repository root:
    backend\\.venv\\Scripts\\python.exe -X utf8 -B docs\\teleagent-round5\\A\\validate.py

Only docs/teleagent-round5/A/ is written. No model, database, network, Docker,
existing validator, baseline or production card is modified.
"""
from __future__ import annotations

import difflib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PILOT = "nuan yui mama sister hinata zhongli".split()
CARD_DIR = ROOT / "backend" / "prompts" / "personas_v3_drafts"
CASES_FILE = ROOT / "docs" / "teleagent-round5" / "dev-cases.json"
COMPARE_KEYS = (
    "behavior", "move", "subject", "stage", "distance", "stage_reason",
    "advice", "question", "kb", "irony",
)
MODIFIED_RUNTIME_FIELDS = (
    "cognition.first_attention",
    "cognition.emotion_reading",
    "communication.rhythm",
    "communication.vocabulary",
    "communication.silence_style",
    "emotion_expression.user_good_news",
)
EXPECTED_CHANGED_DEMOS = {"daily_chat", "setback"}
ROLE_TOKENS = ("小窝", "柚子", "妈妈", "姐姐", "雏田", "钟离", "妈", "姐", "火影忍者", "原神")


def configure_runtime(candidate_dir: Path | None = None) -> None:
    """Set every offline switch before importing application modules."""
    os.environ.update({
        "LLM_ENABLED": "false",
        "DEBUG": "true",
        "DATABASE_URL": "",
        "DIALOG_POLICY_ENABLED": "true",
        "DIALOG_POLICY_PERSONAS": "*",
        "ROLE_CARDS_ENABLED": "true",
        "DIALOGUE_ENGINE_V3": "true",
        "PYTHONDONTWRITEBYTECODE": "1",
    })
    if candidate_dir is None:
        os.environ.pop("PERSONALITY_V3_DIR", None)
    else:
        os.environ["PERSONALITY_V3_DIR"] = str(candidate_dir)
    sys.dont_write_bytecode = True
    backend = str(ROOT / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def value_at(data: dict, dotted: str):
    value = data
    for part in dotted.split("."):
        value = value[part]
    return value


def changed_paths(before, after, prefix="") -> list[str]:
    if type(before) is not type(after):
        return [prefix]
    if isinstance(before, dict):
        out = []
        for key in sorted(set(before) | set(after)):
            path = f"{prefix}.{key}" if prefix else key
            if key not in before or key not in after:
                out.append(path)
            else:
                out.extend(changed_paths(before[key], after[key], path))
        return out
    if isinstance(before, list):
        if before == after:
            return []
        return [prefix]
    return [] if before == after else [prefix]


def validate_cards() -> tuple[dict, dict]:
    """Validate candidates in memory against the current original 30-card set."""
    configure_runtime()
    from app import personas
    from app.services.llm_reply import _policy_violation
    from app.services.personality_engine import load_all, validate_all, validate_personality

    original_raw = {path.stem: read_json(path) for path in CARD_DIR.glob("*.json")}
    original = load_all()
    registered_ids = {p["id"] for p in personas.PERSONAS}
    assert len(original) == 30, f"原卡数量不是 30：{len(original)}"
    assert set(original) == registered_ids, "原卡 ID 与 personas.md 注册 ID 不一致"

    merged = dict(original)
    per_card = {}
    problems = []
    for pid in PILOT:
        candidate_path = HERE / "cards" / f"{pid}.json"
        raw = read_json(candidate_path)
        card = validate_personality(raw, source=f"A/cards/{pid}.json")
        base = original[pid]
        base_raw = original_raw[pid]
        checks = {
            "schema_version": raw["schema_version"] == base_raw["schema_version"] == "3.0",
            "identity": card.identity == base.identity,
            "filename_and_persona_id": card.identity.persona_id == pid == candidate_path.stem,
            "guardrails": card.guardrails == base.guardrails,
            "relationship_boundaries": card.relationship.boundaries == base.relationship.boundaries,
            "example_ids": [e.id for e in card.dialogue_examples] == [e.id for e in base.dialogue_examples],
            "example_situations": [e.situation for e in card.dialogue_examples] == [e.situation for e in base.dialogue_examples],
            "example_behaviors": [e.behavior for e in card.dialogue_examples] == [e.behavior for e in base.dialogue_examples],
            "traits_unchanged": card.traits == base.traits,
            "behavior_preferences_unchanged": card.behavior_preferences == base.behavior_preferences,
        }
        failed = [name for name, ok in checks.items() if not ok]
        if failed:
            problems.append(f"{pid}: {failed}")

        changed = changed_paths(base_raw, raw)
        allowed_exact = set(MODIFIED_RUNTIME_FIELDS) | {"design_notes"}
        allowed_demo = "dialogue_examples"
        unexpected = [p for p in changed if p not in allowed_exact and p != allowed_demo]
        if unexpected:
            problems.append(f"{pid}: 非授权候选字段变化 {unexpected}")

        changed_demos = {
            new.situation
            for old, new in zip(base.dialogue_examples, card.dialogue_examples)
            if old != new
        }
        if changed_demos != EXPECTED_CHANGED_DEMOS:
            problems.append(f"{pid}: 实际改写情境为 {sorted(changed_demos)}")

        rewritten_lines = []
        policy_findings = []
        for example in card.dialogue_examples:
            if example.situation not in EXPECTED_CHANGED_DEMOS:
                continue
            for turn in example.turns:
                if turn.role != "assistant":
                    continue
                rewritten_lines.append(turn.content)
                leaked = [token for token in ROLE_TOKENS if token in turn.content]
                if leaked:
                    problems.append(f"{pid}/{example.id}: 改写台词含身份依赖 {leaked}")
                if example.situation == "setback":
                    policy = {
                        "allow_question": False,
                        "allow_advice": False,
                        "card": {"stage": "first_meeting"},
                    }
                    violation = _policy_violation(turn.content, policy)
                    if violation:
                        policy_findings.append({"example": example.id, "text": turn.content,
                                                "violation": violation})
        if policy_findings:
            problems.append(f"{pid}: 多人委屈示范违反拒绝建议/追问约束")

        merged[pid] = card
        per_card[pid] = {
            "checks": checks,
            "changed_paths": changed,
            "changed_demo_situations": sorted(changed_demos),
            "rewritten_assistant_lines_creative_examples": rewritten_lines,
            "setback_policy_findings": policy_findings,
        }

    report = validate_all(merged, expected_ids=registered_ids)
    if not report.ok:
        problems.extend(report.errors)
    result = {
        "ok": not problems,
        "single_card_validate_personality": "six passed" if not problems else "see problems",
        "validate_all": report.as_dict(),
        "registered_id_count": len(registered_ids),
        "candidate_count": len(PILOT),
        "generated_text_label": "所有候选新增台词均为创作示例，非模型输出或真人盲评结果",
        "per_card": per_card,
        "problems": problems,
    }
    return result, {pid: merged[pid].model_dump(mode="json") for pid in PILOT}


def run_preview(mode: str) -> dict:
    """Child-process entry point. Candidate mode builds a complete temporary 30-card directory."""
    temp_parent = HERE / ".temp"
    temp_parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"preview-{mode}-", dir=temp_parent) as temp:
        if mode == "candidate":
            directory = Path(temp)
            for source in CARD_DIR.glob("*.json"):
                shutil.copyfile(source, directory / source.name)
            for pid in PILOT:
                shutil.copyfile(HERE / "cards" / f"{pid}.json", directory / f"{pid}.json")
            assert len(list(directory.glob("*.json"))) == 30
            configure_runtime(directory)
        elif mode == "baseline":
            configure_runtime()
        else:
            raise ValueError(mode)

        # Imports intentionally occur after offline switches and PERSONALITY_V3_DIR.
        from app import personas
        from app.services import dialogue_engine
        from app.services.personality_engine import drafts_dir, load_all, validate_all

        cards = load_all()
        check = validate_all(cards, {p["id"] for p in personas.PERSONAS})
        assert check.ok and len(cards) == 30, check.errors
        cases = read_json(CASES_FILE)
        rows = {}
        for pid in PILOT:
            rows[pid] = {}
            for case in cases:
                result = dialogue_engine.preview(pid, personas.get(pid)["rhythm"], case["turns"])
                rows[pid][case["id"]] = result["results"]
        return {
            "mode": mode,
            "type": "development_rule_preview_only_not_model_output",
            "directory_used": "temporary_complete_30_card_directory" if mode == "candidate" else "current_production_cards_read_only",
            "loaded_card_count": len(cards),
            "validate_all_ok": check.ok,
            "rows": rows,
        }


def context_line_diff(before: str, after: str) -> list[str]:
    return [
        line for line in difflib.ndiff(before.splitlines(), after.splitlines())
        if line.startswith("- ") or line.startswith("+ ")
    ]


def field_expected(field: str, row: dict) -> bool:
    behavior = row["behavior"]
    move = row.get("move")
    subject = row.get("subject")
    focus_shift = "以用户最新强调的部分" in row["context"]
    direct_composition = "只转述用户已经说过的事实" in row["context"]
    if field == "cognition.first_attention":
        return behavior == "listen" and move != "quiet" and not (
            subject == "mixed" and not focus_shift
        )
    if field == "cognition.emotion_reading":
        return behavior == "listen" and subject == "mixed" and not focus_shift
    if field == "communication.rhythm":
        return behavior == "listen" and move not in ("space", "quiet")
    if field == "communication.silence_style":
        return behavior == "listen" and move == "space"
    if field == "communication.vocabulary":
        return behavior == "chat" or (behavior == "help" and not direct_composition)
    if field == "emotion_expression.user_good_news":
        return behavior == "celebrate"
    return False


def compare_previews(baseline: dict, candidate: dict, candidate_raw: dict) -> dict:
    positions = 0
    action_differences = []
    context_differences = []
    field_observation = {
        pid: {field: {"expected_positions": 0, "observed_positions": 0,
                      "expected_but_missing": []}
              for field in MODIFIED_RUNTIME_FIELDS}
        for pid in PILOT
    }
    pair_rows = {(a, b): {"positions": 0, "same_move": 0, "same_behavior": 0,
                          "same_permissions": 0, "same_action_vector": 0}
                 for i, a in enumerate(PILOT) for b in PILOT[i + 1:]}

    for pid in PILOT:
        for case_id, before_rows in baseline["rows"][pid].items():
            after_rows = candidate["rows"][pid][case_id]
            assert len(before_rows) == len(after_rows)
            for index, (before, after) in enumerate(zip(before_rows, after_rows), 1):
                positions += 1
                action_before = {key: before.get(key) for key in COMPARE_KEYS}
                action_after = {key: after.get(key) for key in COMPARE_KEYS}
                if action_before != action_after:
                    action_differences.append({
                        "persona": pid, "case": case_id, "turn": index,
                        "baseline": action_before, "candidate": action_after,
                    })
                if before["context"] != after["context"]:
                    context_differences.append({
                        "persona": pid, "case": case_id, "turn": index,
                        "behavior": after["behavior"], "move": after["move"],
                        "changed_lines": context_line_diff(before["context"], after["context"]),
                    })
                for field in MODIFIED_RUNTIME_FIELDS:
                    if not field_expected(field, after):
                        continue
                    obs = field_observation[pid][field]
                    obs["expected_positions"] += 1
                    value = value_at(candidate_raw[pid], field)
                    if value and value in after["context"]:
                        obs["observed_positions"] += 1
                    else:
                        obs["expected_but_missing"].append(f"{case_id}#{index}")

    for i, left_pid in enumerate(PILOT):
        for right_pid in PILOT[i + 1:]:
            pair = pair_rows[(left_pid, right_pid)]
            for case_id in candidate["rows"][left_pid]:
                left_rows = candidate["rows"][left_pid][case_id]
                right_rows = candidate["rows"][right_pid][case_id]
                for left, right in zip(left_rows, right_rows):
                    pair["positions"] += 1
                    pair["same_move"] += left.get("move") == right.get("move")
                    pair["same_behavior"] += left["behavior"] == right["behavior"]
                    same_permissions = (left["advice"] == right["advice"]
                                        and left["question"] == right["question"])
                    pair["same_permissions"] += same_permissions
                    pair["same_action_vector"] += all(
                        left.get(key) == right.get(key) for key in COMPARE_KEYS
                    )

    pair_output = []
    for (left, right), counts in pair_rows.items():
        pair_output.append({"pair": [left, right], **counts})
    missing = [
        {"persona": pid, "field": field, **obs}
        for pid, fields in field_observation.items()
        for field, obs in fields.items()
        if obs["expected_but_missing"]
    ]
    return {
        "type": "offline_preview_comparison_not_reply_quality_score",
        "positions_per_person": sum(len(v) for v in baseline["rows"][PILOT[0]].values()),
        "positions_total": positions,
        "action_or_permission_difference_count": len(action_differences),
        "action_or_permission_differences": action_differences,
        "context_changed_position_count": len(context_differences),
        "context_differences": context_differences,
        "modified_field_observation": field_observation,
        "expected_but_missing_modified_fields": missing,
        "pair_action_similarity": pair_output,
        "note": "vocabulary 的 direct one-sentence answer 路径、quiet 和 close 不提供角色措辞；dialogue_examples 不在 preview context 中展开。动作相同不等于表达相同，也不构成真人辨识度结论。",
    }


def validate_contrast() -> dict:
    text = (HERE / "contrast.md").read_text(encoding="utf-8")
    anonymous = text.split("## 二、匿名映射与差异依据", 1)[0]
    leaked = [token for token in ROLE_TOKENS if token in anonymous]
    label_counts = {f"R{i:02d}": anonymous.count(f"| R{i:02d} |") for i in range(1, 7)}
    problems = []
    if leaked:
        problems.append(f"匿名正文出现姓名或专有称谓：{leaked}")
    if any(count != 3 for count in label_counts.values()):
        problems.append(f"匿名回应表不是六人各三场景：{label_counts}")
    if "创作示例" not in anonymous:
        problems.append("匿名同题文本未标为创作示例")
    return {"anonymous_label_counts": label_counts, "identity_tokens_in_anonymous_body": leaked,
            "problems": problems}


def run_isolated_previews() -> tuple[dict, dict]:
    outputs = {}
    for mode in ("baseline", "candidate"):
        command = [sys.executable, "-X", "utf8", "-B", str(Path(__file__).resolve()),
                   "--preview", mode]
        completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                                   encoding="utf-8", errors="strict", check=False)
        if completed.returncode != 0:
            raise RuntimeError(
                f"{mode} preview failed with exit {completed.returncode}\n"
                f"STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}"
            )
        try:
            outputs[mode] = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"{mode} preview did not return clean JSON\n"
                f"STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}"
            ) from exc
        if completed.stderr:
            outputs[mode]["stderr"] = completed.stderr
    return outputs["baseline"], outputs["candidate"]


def main() -> int:
    validation, _ = validate_cards()
    contrast_check = validate_contrast()
    validation["contrast_check"] = contrast_check
    validation["problems"].extend(contrast_check["problems"])
    baseline, candidate = run_isolated_previews()
    candidate_raw = {pid: read_json(HERE / "cards" / f"{pid}.json") for pid in PILOT}
    comparison = compare_previews(baseline, candidate, candidate_raw)
    if comparison["expected_but_missing_modified_fields"]:
        validation["problems"].append("存在按路径应进入 context 却缺失的候选字段")
    if comparison["action_or_permission_differences"]:
        validation["problems"].append("候选与原稿之间出现非预期动作或权限差异")
    validation["ok"] = not validation["problems"]

    (HERE / "validation_result.json").write_text(
        json.dumps(validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (HERE / "preview_comparison.json").write_text(
        json.dumps({
            "reproduce": "backend\\.venv\\Scripts\\python.exe -X utf8 -B docs\\teleagent-round5\\A\\validate.py",
            "baseline": baseline,
            "candidate": candidate,
            "comparison": comparison,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print("== 单卡与全库校验 ==")
    print(json.dumps({
        "ok": validation["ok"],
        "count": validation["validate_all"]["count"],
        "examples_total": validation["validate_all"]["examples_total"],
        "errors": validation["validate_all"]["errors"],
        "warnings": validation["validate_all"]["warnings"],
        "problems": validation["problems"],
    }, ensure_ascii=False, indent=2))
    print("== 隔离进程 preview 对比 ==")
    print(json.dumps({
        "positions_total": comparison["positions_total"],
        "action_or_permission_difference_count": comparison["action_or_permission_difference_count"],
        "context_changed_position_count": comparison["context_changed_position_count"],
        "expected_but_missing_modified_fields": comparison["expected_but_missing_modified_fields"],
    }, ensure_ascii=False, indent=2))
    print("结果文件：validation_result.json；preview_comparison.json")
    print("总结：", "PASS" if validation["ok"] else "FAIL")
    return 0 if validation["ok"] else 1


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--preview":
        print(json.dumps(run_preview(sys.argv[2]), ensure_ascii=False))
        raise SystemExit(0)
    raise SystemExit(main())
