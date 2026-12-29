# 第十轮 B 组 · 独立检查线索归属与越界

只写 docs/teleagent-round10/B/。其他会话在并行，不清理、不改业务代码、旧交付、共享文档、配置或 Git 历史。不调用模型、不访问网络、密钥、业务库、.temp、任何 private、runs 或其他组文件。允许只读 backend/app/services/ 相关决策代码、backend/tests/test_round7_context.py 的调用方式、docs/teleagent-round8/B/check.py 的离线隔离方式。

## 目标

亲自设计最小对照，验证 ROLE_ATTENTION_ENABLED 开关是否只改变表达，角色会不会把别人经历、过去的猜测、未发生的事情当成用户本轮明说的事实。不要复制生产判断逻辑充当真值。

1. B/cases.jsonl 先写至少 24 对原创最小对照，字段 pair_id、variant、text、history、act、intent、emotion、subject、expected、why。覆盖本人和他人、转述和引语、明确与否定、假设与实现、跨分句省略与主体切换、多线索竞争、原场景优先、用户改口、代写、安静与距离、助手虚构旧事实和用户转移话题。兼顾能触发与不应触发；歧义单列。期望按事实判断，避免要求所有人都命中线索。
2. B/check.py 用 backend/.venv/Scripts/python.exe -X utf8 -B 运行。导入前隔离配置，关闭 LLM 和独立语义 LLM，禁止网络连接，使用进程内合成轨迹，禁止启动服务或连接业务库。通过真实 interpret、decide、role_card.plan、enrich、turn_plan.render 回放，不直接调用正则代替主流程。六个试点角色与一个非试点 anime 各自开关 ROLE_ATTENTION_ENABLED，分别从同一份初始状态开始。其他开关保持开启。
3. 比较建议和提问权限、行为、工具权限、事实主体、事实限制、关系状态与下一轮状态。检查原本已匹配的场景没有被抢占，特殊任务和安静场景不被加戏，提示中没有落选角度、用户原文或历史助手原文被拼成系统指令，新增轨迹中只有固定标签和配置文本。对多线索检查是否按配置选首个有效项。区分新引入的错误、原有错误、保守漏选和预期不明确。
4. B/results.json 保存可复现记录。B/findings.md 写最值得修的三个问题、最小复现、影响和建议。列出命中数、合格分母、误命中和漏选，不用总命中率证明质量。硬错误或不变量失败退出非零，保留失败样例。README.md 写真实运行命令、结果和局限。全部是合成输入与规则回放。

最终只汇报本组数量、关键风险、文件及检查状态。发现问题留给 Codex 处理，不改产品代码。
