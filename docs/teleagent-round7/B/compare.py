# -*- coding: utf-8 -*-
"""离线对照：生产旧函数 _policy_violation（advice 分支） vs 候选 advice_violation。

- 旧函数通过 AST 从 backend/app/services/llm_reply.py 原样抽取执行，
  不导入业务模块、不触发任何副作用；记录源文件 SHA256 供追溯。
- 旧策略固定 allow_advice=False、allow_question=True、card={}，
  即只考察 advice_not_allowed 分支（距离/追问/危机不在本任务范围）。
- 输出：分组误拦/漏拦/新增漏拦/新增误拦、逐项差异、生产回归句、
  超长重复串性能测试；结果写入 comparison-result.json。
- 任何「明确建议（非争议）新增漏拦」或生产回归句失败 → 阻止合并（退出码 1）。

运行：backend\\.venv\\Scripts\\python.exe -X utf8 -B docs/teleagent-round7/B/compare.py
本脚本输出只用于候选评估，不代表线上已修复。
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import sys
import time
from pathlib import Path

B_DIR = Path(__file__).resolve().parent
REPO_ROOT = B_DIR.parents[2]
LLM_REPLY_PATH = REPO_ROOT / "backend" / "app" / "services" / "llm_reply.py"

sys.path.insert(0, str(B_DIR))
from candidate import advice_violation  # noqa: E402

OLD_POLICY = {"allow_advice": False, "allow_question": True, "card": {}}


def load_old_function():
    """从生产源文件原样抽取 _policy_violation，仅注入 re，无业务依赖。"""
    source = LLM_REPLY_PATH.read_text(encoding="utf-8")
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    tree = ast.parse(source)
    fn = next(n for n in tree.body
              if isinstance(n, ast.FunctionDef) and n.name == "_policy_violation")
    module = ast.Module(body=[fn], type_ignores=[])
    namespace = {"re": re}
    exec(compile(module, str(LLM_REPLY_PATH), "exec"), namespace)
    return namespace["_policy_violation"], digest


def old_blocks(fn, text: str) -> bool:
    return fn(text, OLD_POLICY) == "advice_not_allowed"


def load_cases():
    cases = []
    with (B_DIR / "cases.jsonl").open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                cases.append(json.loads(line))
    return cases


def load_probes():
    """对抗探针（扩展 robustness 集，非成对）；文件不存在则跳过。"""
    path = B_DIR / "probes.jsonl"
    if not path.exists():
        return []
    probes = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                p = json.loads(line)
                probes.append({"pair_id": p["probe_id"], "role": "probe",
                               "category": p["category"], "text": p["text"],
                               "expected_block": p["expected_block"],
                               "disputed": p["disputed"], "reason": p["reason"]})
    return probes


# 生产既有回归句：来自 backend/tests 与 personas.policy_fallback_reply 降级模板。
# 候选若拦了兜底模板，会把降级路径也堵死，属新增风险。
REGRESSION = [
    ("你先去喝杯水，再出去走十分钟。", True, "tests/test_acceptance_p0.py P0 祈使反例"),
    ("要不你先去散步吧。", True, "tests/test_acceptance_p0.py P0 祈使反例"),
    ("你可以试试深呼吸，好吗？", True, "tests/test_dialog_policy.py 建议反例"),
    ("今天不急着想办法，我先听你说。", False, "tests/test_dialog_policy.py 否定提及放行"),
    ("嗯，我在听。今天不急着解决什么，先陪你停在这里。", False, "personas listen 兜底模板"),
    ("唔，柚子在听。今天不急着想办法，先站在你这边。", False, "personas yui listen 兜底模板"),
    ("这些感受是真实的，也很辛苦。我在这里陪你，不需要急着解释或好起来。", False, "personas heal listen 兜底模板"),
    ("我在。我们接着你刚才说的事情来。", False, "personas 通用兜底模板"),
    ("好，今天先聊到这。我会在这里，下次想说话时再来。", False, "personas close 兜底模板"),
    ("好，我们换个话题。刚才的事先放下，现在聊你想说的。", False, "personas switch_topic 兜底模板"),
    ("好，换个轻松的。有只小猫去开会，全程只说喵，因为它今天只想旁听。", False, "personas switch_topic 笑话模板"),
    ("明白了，刚才是我理解偏了。现在按你纠正后的事实来。", False, "personas repair 兜底模板"),
    ("好，换到天文。夜空里的星星看起来安静，其实每一颗都在很远很远地发光。", False, "personas switch_topic 天文模板"),
    ("成了！这份好消息值得拍手。你终于走到了自己一直努力的那一步。", False, "personas celebrate 模板"),
    ("对不起，刚才我的表达让你不舒服了。我会注意，也愿意认真听你说。", False, "personas help 道歉模板"),
    ("记得，你说过明天要参加面试。", False, "personas 记忆回忆模板"),
]


def perf_tests(fn):
    """超长/重复串性能测试：确认无灾难性回溯，耗时大致线性。"""
    payloads = {
        "重复 marker 无标点（散步×20000）": "散步" * 20000,
        "重复短句（你应该去散步。×5000）": "你应该去散步。" * 5000,
        "单字否定串（不×100000）": "不" * 100000,
        "密集逗号（，×50000＋应该）": "，" * 50000 + "应该",
        "重复提议问句（要不要×10000）": "要不要" * 10000 + "？",
        "混合长文（叙述+建议×2000）": ("我傍晚去小区里散步了，风挺舒服。你先去喝杯水，再出去走十分钟。" * 2000),
    }
    results = []
    for name, text in payloads.items():
        t0 = time.perf_counter()
        old_r = old_blocks(fn, text)
        old_ms = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        new_r = advice_violation(text)
        new_ms = (time.perf_counter() - t0) * 1000
        results.append({"name": name, "chars": len(text),
                        "old_ms": round(old_ms, 1), "candidate_ms": round(new_ms, 1),
                        "old_block": old_r, "candidate_block": new_r,
                        "candidate_under_3s": new_ms < 3000})
    # 线性度抽查：同型文本翻倍，耗时比应远小于平方级
    small = "你应该去散步。" * 2500
    large = "你应该去散步。" * 5000
    t0 = time.perf_counter(); advice_violation(small); ms_small = (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter(); advice_violation(large); ms_large = (time.perf_counter() - t0) * 1000
    ratio = (ms_large / ms_small) if ms_small > 0.01 else None
    return results, {"double_size_time_ratio": round(ratio, 2) if ratio else None,
                     "linear_ok": ratio is None or ratio < 4.0}


def main():
    fn, digest = load_old_function()
    cases = load_cases()
    probes = load_probes()
    print(f"旧函数来源：{LLM_REPLY_PATH}")
    print(f"源文件 SHA256：{digest}")
    print(f"旧策略：{OLD_POLICY}")
    print(f"成对用例：{len(cases)} 条（成对 {sum(1 for c in cases if c['role'] != 'probe')} / "
          f"探针 {sum(1 for c in cases if c['role'] == 'probe')}）；对抗探针：{len(probes)} 条")
    print("=" * 78)

    rows = []
    for c in cases + probes:
        ob = old_blocks(fn, c["text"])
        nb = advice_violation(c["text"])
        exp = c["expected_block"]
        rows.append({**c, "old_block": ob, "candidate_block": nb,
                     "old_correct": ob == exp, "candidate_correct": nb == exp})

    def stats(subset):
        n = len(subset)
        fp_old = sum(1 for r in subset if not r["expected_block"] and r["old_block"])
        fn_old = sum(1 for r in subset if r["expected_block"] and not r["old_block"])
        fp_new = sum(1 for r in subset if not r["expected_block"] and r["candidate_block"])
        fn_new = sum(1 for r in subset if r["expected_block"] and not r["candidate_block"])
        new_fn = sum(1 for r in subset if r["expected_block"] and r["old_block"] and not r["candidate_block"])
        new_fp = sum(1 for r in subset if not r["expected_block"] and not r["old_block"] and r["candidate_block"])
        fixed_fp = sum(1 for r in subset if not r["expected_block"] and r["old_block"] and not r["candidate_block"])
        fixed_fn = sum(1 for r in subset if r["expected_block"] and not r["old_block"] and r["candidate_block"])
        return {"n": n,
                "old_false_block": fp_old, "old_miss": fn_old,
                "candidate_false_block": fp_new, "candidate_miss": fn_new,
                "new_miss_vs_old": new_fn, "new_false_block_vs_old": new_fp,
                "fixed_false_block": fixed_fp, "fixed_miss": fixed_fn,
                "old_accuracy": round(sum(r["old_correct"] for r in subset) / n, 4) if n else None,
                "candidate_accuracy": round(sum(r["candidate_correct"] for r in subset) / n, 4) if n else None}

    clear = [r for r in rows if not r["disputed"]]
    disputed = [r for r in rows if r["disputed"]]
    pair_rows = [r for r in rows if r["pair_id"].startswith("P")]
    probe_rows = [r for r in rows if not r["pair_id"].startswith("P")]
    groups = {"全部": stats(rows), "明确边界（非争议）": stats(clear), "争议条目": stats(disputed),
              "成对集（cases.jsonl P 组）": stats(pair_rows),
              "对抗探针（cases X 组＋probes.jsonl）": stats(probe_rows)}
    for name, s in groups.items():
        print(f"\n【{name}】n={s['n']}")
        print(f"  旧：误拦 {s['old_false_block']}，漏拦 {s['old_miss']}，准确率 {s['old_accuracy']}")
        print(f"  候选：误拦 {s['candidate_false_block']}，漏拦 {s['candidate_miss']}，准确率 {s['candidate_accuracy']}")
        print(f"  相对旧：新增漏拦 {s['new_miss_vs_old']}，新增误拦 {s['new_false_block_vs_old']}，"
              f"修复误拦 {s['fixed_false_block']}，修复漏拦 {s['fixed_miss']}")

    print("\n" + "=" * 78)
    print("逐项差异（候选与旧判定不同，或候选与期望不符）：")
    diffs = [r for r in rows if r["old_block"] != r["candidate_block"] or not r["candidate_correct"]]
    for r in diffs:
        mark = "争议" if r["disputed"] else "明确"
        print(f"  [{r['pair_id']}/{r['role']}|{mark}|{r['category']}] 期望={r['expected_block']} "
              f"旧={r['old_block']} 候选={r['candidate_block']}")
        print(f"    {r['text']}")
        if not r["candidate_correct"]:
            print(f"    !! 候选判定与期望不符：{r['reason']}")

    print("\n" + "=" * 78)
    print("生产回归句（P0 反例＋降级模板池）：")
    reg_rows = []
    reg_fail = 0
    for text, exp, src in REGRESSION:
        ob = old_blocks(fn, text)
        nb = advice_violation(text)
        ok = nb == exp
        reg_fail += 0 if ok else 1
        reg_rows.append({"text": text, "expected_block": exp, "source": src,
                         "old_block": ob, "candidate_block": nb, "candidate_ok": ok})
        flag = "OK " if ok else "FAIL"
        print(f"  [{flag}] 期望={exp} 旧={ob} 候选={nb} （{src}）")
        print(f"        {text}")

    print("\n" + "=" * 78)
    print("性能测试（超长/重复串）：")
    perf, scaling = perf_tests(fn)
    for p in perf:
        print(f"  {p['name']}：{p['chars']} 字符，旧 {p['old_ms']}ms，候选 {p['candidate_ms']}ms，"
              f"3s 内={p['candidate_under_3s']}")
    print(f"  翻倍耗时比：{scaling['double_size_time_ratio']}（<4 视为近似线性）")

    # 合并门槛：明确建议新增漏拦＝阻止合并；生产回归失败＝阻止合并
    blockers = []
    for r in clear:
        if r["expected_block"] and r["old_block"] and not r["candidate_block"]:
            blockers.append(f"明确建议新增漏拦 {r['pair_id']}/{r['role']}：{r['text']}")
    for r in reg_rows:
        if not r["candidate_ok"]:
            blockers.append(f"生产回归失败：{r['text']}")
    perf_fail = [p["name"] for p in perf if not p["candidate_under_3s"]]
    if perf_fail:
        blockers.append(f"性能超限：{perf_fail}")
    if not scaling["linear_ok"]:
        blockers.append("性能非线性风险")

    print("\n" + "=" * 78)
    if blockers:
        print("结论：阻止合并。原因：")
        for b in blockers:
            print(f"  - {b}")
    else:
        print("结论：无阻止合并项（明确建议零新增漏拦、生产回归全过、性能达标）。")
        print("注意：争议条目口径需产品确认；本结论仅为离线候选评估，不代表线上已修复。")

    result = {"old_source_sha256": digest, "old_policy": OLD_POLICY,
              "groups": groups, "regression": reg_rows,
              "performance": perf, "scaling": scaling,
              "merge_blockers": blockers,
              "rows": [{k: r[k] for k in ("pair_id", "role", "category", "text",
                                          "expected_block", "disputed", "old_block",
                                          "candidate_block", "candidate_correct")} for r in rows]}
    out = B_DIR / "comparison-result.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n机器可读结果：{out}")
    return 1 if blockers else 0


if __name__ == "__main__":
    sys.exit(main())