#!/usr/bin/env python3
"""离线运行 dialogue_engine.preview，仅写本脚本所在目录。

基线是本地规则决策，不是模型回复、自然度或角色辨识度实测。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BACKEND = REPO / "backend"

# 必须在导入应用模块前设置；不启动服务、不访问数据库、不发起模型请求。
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
os.environ["LLM_ENABLED"] = "false"
os.environ["LLM_API_KEY"] = ""
os.environ["JWT_SECRET"] = ""
os.environ["ADMIN_PASSWORD"] = ""
os.environ["DATABASE_URL"] = ""
os.environ["DEBUG"] = "true"
os.environ["DIALOGUE_ENGINE_V3"] = "true"
os.environ["DIALOG_POLICY_ENABLED"] = "true"
os.environ["ROLE_CARDS_ENABLED"] = "true"
os.environ["DIALOG_POLICY_PERSONAS"] = "*"
os.environ["PERSONA_MEMORY_READ_ENABLED"] = "false"
os.environ["PERSONA_MEMORY_WRITE_ENABLED"] = "false"
sys.path.insert(0, str(BACKEND))

MISSING_OBSERVATIONS = [
    "reply",
    "kb",
    "action_kind",
    "reply_source",
    "distance",
    "stage",
    "degraded",
    "latency_ms",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def compare(expected: dict, observed: dict) -> list[dict]:
    """只比较 cases.json 明示的机器预期；多解字段均为允许值列表。"""
    deviations: list[dict] = []
    for field in ("behavior", "move", "subject", "distance", "stage"):
        if field not in expected:
            continue
        actual = observed.get(field)
        allowed = expected[field]
        if field not in observed:
            deviations.append({"kind": "missing_expected_field", "field": field,
                               "expected": allowed, "actual": None})
        elif actual not in allowed:
            deviations.append({"kind": "value_outside_allowed_set", "field": field,
                               "expected": allowed, "actual": actual})
    for field in ("irony", "advice", "question", "kb"):
        if field not in expected:
            continue
        actual = observed.get(field)
        if field not in observed:
            deviations.append({"kind": "missing_expected_field", "field": field,
                               "expected": expected[field], "actual": None})
        elif actual is not expected[field]:
            deviations.append({"kind": "boolean_mismatch", "field": field,
                               "expected": expected[field], "actual": actual})
    if "context_equals" in expected and observed.get("context") != expected["context_equals"]:
        deviations.append({"kind": "context_mismatch", "field": "context",
                           "expected": expected["context_equals"],
                           "actual": observed.get("context")})
    for needle in expected.get("context_contains_all", []):
        if needle not in (observed.get("context") or ""):
            deviations.append({"kind": "context_constraint_missing", "field": "context",
                               "expected_substring": needle,
                               "actual": observed.get("context")})
    return deviations


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=HERE / "cases.json")
    parser.add_argument("--output", type=Path, default=HERE / "baseline.json")
    parser.add_argument("--deviations", type=Path, default=HERE / "deviations.json")
    args = parser.parse_args()
    cases_path = args.cases.resolve()
    output_path = args.output.resolve()
    deviations_path = args.deviations.resolve()
    for path in (output_path, deviations_path):
        if HERE not in path.parents:
            raise ValueError("输出只能写入 docs/teleagent-round4/C/")

    spec = json.loads(cases_path.read_text(encoding="utf-8"))
    if len(spec["personas"]) != 6 or len(spec["cases"]) != 8:
        raise ValueError("本基线固定为 6 角色 × 8 场景")
    if any(len(case["turns"]) != 3 for case in spec["cases"]):
        raise ValueError("每场景必须为连续三轮")
    if not (BACKEND / "prompts" / "personas.md").is_file():
        raise FileNotFoundError("缺少现有角色卡，拒绝触发自动初始化")
    source_paths = [
        BACKEND / "app" / "services" / "dialogue_engine.py",
        BACKEND / "app" / "services" / "dialog_policy.py",
        BACKEND / "app" / "services" / "role_card.py",
        BACKEND / "app" / "services" / "semantic_understanding" / "rules.py",
        BACKEND / "app" / "services" / "relationship.py",
        BACKEND / "app" / "services" / "personality_engine" / "loader.py",
        BACKEND / "app" / "personas.py",
        BACKEND / "app" / "emotion" / "rule_engine.py",
        BACKEND / "app" / "emotion" / "intent.py",
        BACKEND / "prompts" / "personas.md",
    ] + [BACKEND / "prompts" / "personas_v3_drafts" / f"{pid}.json"
         for pid in spec["personas"]]
    sources_before = {str(path.relative_to(REPO)).replace("\\", "/"): sha256(path)
                      for path in source_paths}
    cases_hash_before = sha256(cases_path)

    # 应用配置模块默认会读取 .env。本离线任务不需要也不授权读取其中内容，
    # 因此只在本次导入期间对该文件名返回空文本；其余项目文件保持正常只读加载。
    original_read_text = Path.read_text
    def without_dotenv(self, *read_args, **read_kwargs):
        if self.name == ".env":
            return ""
        return original_read_text(self, *read_args, **read_kwargs)
    Path.read_text = without_dotenv
    try:
        from app import personas
        from app.services import dialogue_engine
    finally:
        Path.read_text = original_read_text

    runs = []
    flat = []
    for persona_id in spec["personas"]:
        persona = personas.get(persona_id)
        if not persona or not persona.get("rhythm"):
            raise ValueError(f"角色缺少现有 rhythm：{persona_id}")
        for case in spec["cases"]:
            texts = [turn["text"] for turn in case["turns"]]
            run = {"persona_id": persona_id, "case_id": case["id"],
                   "status": "ok", "exception": None, "profile": None, "decisions": []}
            try:
                result = dialogue_engine.preview(persona_id, persona["rhythm"], texts)
                run["profile"] = {key: result.get(key) for key in (
                    "focus", "values", "examples", "traits", "stages", "weights")}
                results = result.get("results", [])
                for index, turn_spec in enumerate(case["turns"]):
                    if index >= len(results):
                        observed = None
                        status = "missing"
                        deviations = [{"kind": "missing_preview_result", "field": "results",
                                       "expected_index": index, "actual_length": len(results)}]
                        missing = list(MISSING_OBSERVATIONS)
                    else:
                        observed = results[index]
                        status = "ok"
                        deviations = compare(turn_spec["expected"], observed)
                        missing = [field for field in MISSING_OBSERVATIONS if field not in observed]
                    decision = {
                        "turn": turn_spec["turn"], "text": turn_spec["text"],
                        "status": status, "observed": observed,
                        "expected": turn_spec["expected"], "deviations": deviations,
                        "missing_observations": missing,
                    }
                    run["decisions"].append(decision)
                    flat.append({"persona_id": persona_id, "case_id": case["id"], **decision})
            except Exception as exc:  # 保留异常，不把失败场景丢弃或改写成通过。
                run["status"] = "exception"
                run["exception"] = {"type": type(exc).__name__, "message": str(exc)}
                for turn_spec in case["turns"]:
                    deviations = [{"kind": "preview_exception", "type": type(exc).__name__,
                                   "message": str(exc)}]
                    decision = {
                        "turn": turn_spec["turn"], "text": turn_spec["text"],
                        "status": "exception", "observed": None,
                        "expected": turn_spec["expected"], "deviations": deviations,
                        "missing_observations": list(MISSING_OBSERVATIONS),
                    }
                    run["decisions"].append(decision)
                    flat.append({"persona_id": persona_id, "case_id": case["id"], **decision})
            runs.append(run)

    kind_counts: dict[str, int] = {}
    persona_counts: dict[str, int] = {}
    case_counts: dict[str, int] = {}
    for item in flat:
        if item["deviations"]:
            persona_counts[item["persona_id"]] = persona_counts.get(item["persona_id"], 0) + 1
            case_counts[item["case_id"]] = case_counts.get(item["case_id"], 0) + 1
        for deviation in item["deviations"]:
            kind = deviation["kind"]
            kind_counts[kind] = kind_counts.get(kind, 0) + 1

    sources_after = {str(path.relative_to(REPO)).replace("\\", "/"): sha256(path)
                     for path in source_paths}
    cases_hash_after = sha256(cases_path)
    if sources_after != sources_before or cases_hash_after != cases_hash_before:
        raise RuntimeError("运行期间题目或决策源文件被并行修改；本次结果未落盘，请在哈希稳定后重跑")
    sources = sources_after
    summary = {
        "decision_slots": len(flat),
        "expected_decision_slots": 144,
        "completed_decisions": sum(item["status"] == "ok" for item in flat),
        "exception_decisions": sum(item["status"] == "exception" for item in flat),
        "missing_decisions": sum(item["status"] == "missing" for item in flat),
        "decisions_with_deviations": sum(bool(item["deviations"]) for item in flat),
        "deviation_instances": sum(len(item["deviations"]) for item in flat),
        "deviation_kinds": dict(sorted(kind_counts.items())),
        "personas_with_deviations": dict(sorted(persona_counts.items())),
        "cases_with_deviations": dict(sorted(case_counts.items())),
        "model_requests": 0,
        "database_requests": 0,
    }
    metadata = {
        "schema_version": 1,
        "evaluation_id": spec["evaluation_id"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "material_kind": "synthetic_zh_fictional",
        "result_kind": "offline_local_rule_preview_not_model_evaluation",
        "preview_entry": "backend/app/services/dialogue_engine.py::preview",
        "cases_sha256": cases_hash_after,
        "source_sha256": sources,
        "snapshot_consistency": "题目与全部已列入的决策源文件在执行前后哈希一致",
        "runtime_flags": {
            "DIALOGUE_ENGINE_V3": True,
            "DIALOG_POLICY_ENABLED": True,
            "ROLE_CARDS_ENABLED": True,
            "DIALOG_POLICY_PERSONAS": "*",
            "LLM_ENABLED": False,
            "PERSONA_MEMORY_READ_ENABLED": False,
            "PERSONA_MEMORY_WRITE_ENABLED": False,
        },
        "limitations": [
            "preview 不模拟助手回复，不能评价自然度、角色可辨识度或真实回复中的无依据事实。",
            "preview 当前返回 kb/distance/stage；kb 只是知识库许可，不等于实际检索或展示。",
            "preview 不返回 action_kind/reply_source，不能据此确认工具卡或降级路径。",
            "preview 不生成 reply，也不测量 degraded/latency_ms；这些字段逐轮保留为缺失观测。",
            "preview 使用本地情绪与意图规则，不代表正式链路的模型语义分析结果。",
            "危机、跨用户串记与跨角色串记不在本次 144 个普通决策中实测。",
        ],
        "snapshot_note": "source_sha256 绑定当前工作区的并行开发快照，不代表干净提交或固定发布版本。",
    }
    dump(output_path, {"metadata": metadata, "summary": summary, "runs": runs})
    dump(deviations_path, {
        "metadata": metadata,
        "summary": summary,
        "items": flat,
        "interpretation": "deviations 是规则预期偏差；missing_observations 是 preview 未暴露的观测字段，不等同于规则失败。",
    })
    print(json.dumps({"baseline": str(output_path), "deviations": str(deviations_path),
                      "summary": summary}, ensure_ascii=False, indent=2))
    return 0 if len(flat) == 144 else 1


if __name__ == "__main__":
    raise SystemExit(main())
