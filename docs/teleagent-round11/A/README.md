# 第十一轮 A 组 · 同题自然表达与事实依据（设计样例）

本组为独立设计草稿，只写 `docs/teleagent-round11/A/`，未改应用、共享文档或其他组文件，未调用项目模型、未启动服务。样例不入生产示范库。

## 产物

- `cases.jsonl`：8 场景 × 6 角色 = 48 行。两对最小对照（motive_absent/present、feeling_absent/present）各只差一句；另四组覆盖观察他人、轻松好消息、日常回忆、只想说说。每行 bad 由 good 只替换一个连续关键点构成。
- `suggestions.json`：六 ID 为键，nuan/hinata/sister/yui 各 1 项，mama/zhongli 各 0 项。before 逐字取自现有 attention 指令，after 为 12–48 字动作指令。未建议调整排序。
- `design.md`：三组（motive_absent、feeling_present、just_talk）小窝/雏田/姐姐互换分析；≥2 处应保留相似的场合；“温柔但替用户作主”vs“听后感”的四步可执行区分；最值得集成的三项及副作用。
- `check.py`：仅标准库自检。

## 自检命令

```powershell
backend/.venv/Scripts/python.exe -B -X utf8 docs/teleagent-round11/A/check.py
```

## 本次结果（exit 0，PASS）

- 最小对照 motive_absent→motive_present、feeling_absent→feeling_present 各仅增一句，去掉该句后等于原片段。
- fault 六类齐全：attribution、invented_event、motive、other、pressure、trait。
- 建议项数：nuan 1、hinata 1、mama 0、sister 1、yui 1、zhongli 0。
- 通过项：字段完整、8 场景 × 6 角色覆盖、同组原话一致、证据逐字存在、good/bad 单点连续差异、候选 cue/before 与当前 response_focus.json 逐字对应、after 长度 12–48。
- 违规标记检查（非自然度评分）：good 不含身份词/口癖/夸张标点，问句不超过 1 个。

## 未覆盖风险

- 自检只验结构与事实约束，不评自然度，也不证明模型真会照此生成；good/bad 是人工设计草稿，未经项目模型实测或真人评分。
- “单点连续差异”用公共前后缀剥离判定，若 bad 的关键点改动分散在两处会被判 FAIL，但语义上是否“只改一个关键点”仍靠人工保证。
- 违规标记检查是黑名单，未列入的身份词/口癖可能漏检；它只查 good，bad 故意含违规词以作反例。
- 最小对照只验证“只差一句”的结构，未验证该句确实是动机/感受的唯一变量（语义由 design.md 人工论证）。
- suggestions 的 after 是否真能改善生成、是否削弱角色指纹，需后续同题实测复评，本组未跑模型。
- 未覆盖高危情绪分流、代写收件人、跨轮追问密度等第十轮其他异常，仅聚焦本轮四类事实边界问题。

> AI生成
