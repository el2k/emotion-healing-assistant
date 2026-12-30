# 第十一轮 A 组 · 同题自然表达与事实依据

独立完成，只写 docs/teleagent-round11/A/。不得修改应用、共享文档或其他组文件。只可读取本任务、backend/app/services/response_focus.json、turn_plan.py、backend/prompts/personas.md、docs/teleagent-round10/实测结论.md。全程离线，不读 .env、密钥、数据库、.temp、private、runs、其他组或历史题面。不调用项目模型、不启动服务、不提交、不清理并行改动。

## 任务

小窝 nuan、雏田 hinata、妈妈 mama、姐姐 sister、柚子 yui、钟离 zhongli 在同一情境下应能表现出不同的接话动作。尤其比较小窝和雏田。允许事实单一时自然趋同，不靠身份词、昵称、口癖、夸张标点区分。第十轮主要问题是替用户解释选择、推测旧事、给对方贴性格标签、连着追问。不要写通用大段提示词，勿堆砌“接住”“留白”等抽象说明。

1. 先写 cases.jsonl。8 个原创生活片段，每个片段六人原话相同，共 48 行。含两对只差一句的最小对照，分别区分有无亲口说出动机、有无本人表达的感受。另外四组覆盖观察他人、轻松的好消息、日常回忆、只想说说。字段 scene、persona_id、user_text、evidence、operation、good、bad、fault、reason。evidence 是逐字原文片段，operation 是具体回应动作。good 写一句能发出的自然回复，bad 只改一个关键点造成违和。fault 取 motive、trait、invented_event、attribution、pressure、other，reason 说明证据缺口。样例只作设计草稿，不入生产示范库。
2. 写 suggestions.json。以六个 ID 为键，每人最多两项，零项可接受。每项含 cue、before、after、why、risk。before 逐字对应现有 attention 指令，cue 必须是该角色已有键，after 为 12 至 48 字的动作指令，保留角色个性。不给出新权限，不用台词作为指令。若建议调整排序，另在 design.md 给出同输入正反两例。
3. design.md 选三组做小窝、雏田、姐姐互换分析。列出至少两个应保留相似回复的场合。对“回复听起来温柔但实际替用户作主”和“可以表达自己的听后感”给出可执行区分。挑出最值得集成的三项并说明副作用。
4. check.py 仅用标准库，逐项校验字段、场景与角色覆盖、同组原话一致、证据逐字存在、好坏例差异、候选和当前配置对应，不得把关键词计数当自然度。运行 backend/.venv/Scripts/python.exe -B -X utf8 docs/teleagent-round11/A/check.py。README.md 写命令、结果和未覆盖风险。最终只汇报数量、风险和本组路径，注明是设计样例。
