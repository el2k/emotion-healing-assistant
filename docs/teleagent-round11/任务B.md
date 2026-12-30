# 第十一轮 B 组 · 收件人、事实和追问的独立反例审计

只写 docs/teleagent-round11/B/。禁止改生产代码、其他组、共享文档和 Git 历史。不得访问 .env、网络、模型、业务库、.temp、private 或 runs。可读第十轮 B/check.py 的隔离方法、backend/tests/test_round7_context.py 的调用方式、backend/app/services/ 下有关实现。不得用生产正则或实际输出反推预期。

## 先写预期，再回放

1. cases.jsonl 至少 24 对原创最小对照，每对 a、b 两行。字段 pair_id、variant、history、text、act、intent、emotion、candidate、expected、why。history 是 role/content 的消息数组，candidate 是手写的模拟模型回复。expected 至少包含 recipient_draft、allow_question、kb、verdict，布尔值可为 null 表示无法断定，verdict 取 pass、revise、block、ambiguous。区分给收件人的问句和助手向用户追问。注意不是所有带问号的文本都违规。
2. 覆盖明确代写与询问写法、没有“消息”名词、发给自己或他人、已经写过与现在请求、引号和否定、用户改期保留数量、未知条件需核实、多余承诺、助手旧话污染、同句第二个问号、真实求助与只想说说。每类有正例和反例。有歧义单列。勿使用历史题面。
3. check.py 导入前隔离环境，参照第十轮 B/check.py 屏蔽 .env、禁网络与数据库、关闭模型。六人 nuan、yui、mama、sister、hinata、zhongli 和非试点 anime 分别用真实 interpret、decide、role_card.plan、enrich、turn_plan.render 或实际兼容路径。历史用户轮逐轮重放，每例独立状态。观察 _draft_history、_policy_violation、_needs_revision；必要时用本地假回复模拟一次重写，不调用真实模型。比较 REPLY_GROUNDING_ENABLED 关和开两种模式，检查行为、权限、事实主体、关系和下一轮状态不被改变。非试点只检查兼容性和开关不变量，勿要求它启用试点能力。找不到开关时明确报告，不伪造第二条路径。
4. results.json 写逐例实际决策、期望、差异和合成输入索引。区分原有问题、新增回归、预期不明确。硬错误退出非零，绝不删除失败项或降低预期来通过。findings.md 写前三个风险、最小复现、影响与建议。README.md 记录 backend/.venv/Scripts/python.exe -B -X utf8 docs/teleagent-round11/B/check.py 的真实结果。只汇报本组成果，由 Codex 修生产代码。
