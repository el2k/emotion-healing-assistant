# 第十轮 A 组

[设计与互换分析](design.md) · [候选顺序](attention.json) · [36 个设计例](cases.jsonl)

从仓库根目录运行以下命令。

```powershell
backend/.venv/Scripts/python.exe -B -X utf8 docs/teleagent-round10/A/check.py
backend/.venv/Scripts/python.exe -B -X utf8 docs/teleagent-round10/compare_design.py
```

第一条只用标准库校验结构、顺序和逐字证据。6 个片段各 6 人，36 行，错误 0。四个多线索片段、一个单事实片段、一个不能归给用户的片段。available 为人工语义标注，selected 只表示能够进入候补选择时的首选。回复是设计草稿，没有模型采样。

第二条是集成后的单独检查，借用 B 组隔离入口。对 36 行直接用日常场景检查选中项，与设计的差异 0。真实流程统一注入中性聊天信号，15 行选用候补且均与预期一致，3 行由原场景先处理，12 行采用保守表达，6 行没走该场景。其余 21 行不应算成候补选择成功。换成不同情绪信号或历史时分布可变。这里只对选择作比较，不判定角色回复质量。
