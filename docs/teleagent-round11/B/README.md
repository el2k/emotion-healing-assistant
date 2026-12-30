# 第十一轮 B 组 · 收件人、事实与追问的独立反例审计

## 运行

从仓库根目录：

```powershell
backend/.venv/Scripts/python.exe -B -X utf8 docs/teleagent-round11/B/check.py
```

脚本在独立进程运行，导入前屏蔽本地 `.env`，用审计钩子阻断网络与 SQLite 连接，关闭模型（`LLM_ENABLED=false`、`LLM_API_KEY=""`）。重写模拟用本地假回复同步驱动协程，不调真实模型、不触网。所有输入均为合成，模拟上游意图与情绪，无真实回复或真人评分。

## 真实结果（本次运行）

```json
{"pairs": 26, "cases": 52, "comparisons": 364, "switch_found": true, "grounding_added": 12, "ambiguous": 14, "issues": {"verdict_mismatch": 6}}
```

- 进程退出码：**1**（存在硬失败，按要求保留失败项、不降预期）。
- 硬失败：`verdict_mismatch` 6 条，均为 `date_change_keep_count.b`（nuan/yui/mama/sister/hinata/zhongli 各一），期望 revise、实际 pass。详见 [findings.md](findings.md) 风险一。
- 开关不变量：364 次比较中，决策、下一轮状态、提示、硬拦截零变动；`REPLY_GROUNDING_ENABLED` 关/开行为一致。
- 接地新增重写：恰 12 条（`grounding_mind.a`、`grounding_trait.a` 各 6 试点），均为基础 pass → 开启 revise 的合法新增；非试点 anime 两模式判定完全一致，未启用试点能力。
- 歧义单列：14 条（`ambiguous_bare_question.a`、`ambiguous_intent.a` 各 7 角色），只查不变量。
- 重写模拟：6 次均恰好一次 `reply_revision`，理由注入、旧稿不泄漏；合格假回复采纳、违规假回复返回空兜底。
- `_draft_history`：编辑采纳保留双方历史，新鲜代写只保留用户轮。

## 文件

- [cases.jsonl](cases.jsonl)：26 对原创最小对照（52 条），字段 pair_id/variant/history/text/act/intent/emotion/candidate/expected/why；expected 含 recipient_draft/allow_question/kb/verdict（布尔可为 null，verdict 取 pass/revise/block/ambiguous）。预期先独立标注。
- [check.py](check.py)：隔离环境＋七角色真实链路回放＋双模式对比＋重写模拟＋`_draft_history` 检查。
- [results.json](results.json)：逐例实际决策、期望、差异、合成输入索引，以及重写模拟与历史过滤检查。
- [findings.md](findings.md)：前三个风险、最小复现、影响与建议，并区分原有问题/新增回归/预期不明确。

## 边界

只写本目录，未改生产代码、其他组、共享文档或 Git 历史；未访问 `.env`、网络、模型、业务库、`.temp`、private、runs。未用生产正则或实际输出反推预期，未使用历史题面。生产修复由 Codex 负责。

> AI生成
