# 第十轮 A 组 · 同一条消息里，谁会先注意什么

只写 docs/teleagent-round10/A/。在本项目根目录直接完成文件、运行检查、汇报结果。其他会话在并行，不改业务代码、共享文档或旧交付，不清理、不提交、不部署。全程离线，禁止运行服务、调用项目模型、访问密钥、数据库、.temp、private、runs 及其他组目录。

可读 backend/app/services/role_attention.py、response_focus.json、turn_plan.py、role_cards/、backend/prompts/personas.md，以及 docs/teleagent-round9/实测结论.md。六人依次为 nuan 小窝、yui 柚子、mama 妈妈、sister 姐姐、hinata 雏田、zhongli 钟离。

## 目标

新引擎只在原场景缺少首选线索时，才按每个角色的 attention 顺序挑选另一条有事实依据的线索。你的任务是独立判断现有顺序与接法是否合适，重点解决小窝和雏田混淆、姐姐替人下判断、柚子编经历。不要追求每次都不同。事实只有一个时，允许六人关注同一件事。

1. A/attention.json 以六个角色 ID 为键，值为有序数组。每项仅有 cue 和 instruction。候选键限 effort、choice、preference、relief、joy、concern、distress、longing、memory、witness。每人保留 5 至 9 项，不重复，顺序体现取舍。instruction 用 12 至 48 字的可执行表达指令；不要写台词、口头禅、心理诊断、未经证实的感受或授权。现有条目适合时可保留，逐人说明取舍依据。
2. A/cases.jsonl 创作 6 个原创生活片段，每个片段六人看到完全相同的原文。4 段同时含至少两条明确的本人线索，1 段只有一个事实，1 段信息不足或主体易错。共 36 行，字段 scene、persona_id、user_text、available、selected、evidence、reply、reason。标明你独立标注的候选键、选择及用户原文证据；不该选时 selected 为 null 且 evidence 为空。人物差异体现在选择和回应动作，避免称谓、身份词、虚构亲历与模板。样例只作设计演示。
3. A/design.md 重点比较小窝、雏田、姐姐，逐组交换其中两人的回复，解释哪些可以互换、哪些失去人物特点。给出三条建议保留的旧规则、最多三项最值得改动之处以及各自的副作用。
4. A/check.py 用标准库验证字段、键、角色覆盖、组内原话与候选集合一致、证据原文、排序和首个可用选择一致。把你的语义预期与现有识别能力分开，报告差异，禁止为通过检查改掉原始预期。输出风险及失败统计。不修改引擎。

执行 backend/.venv/Scripts/python.exe -X utf8 -B docs/teleagent-round10/A/check.py。README.md 记录实际结果、复现命令、遗留问题，注明设计样例非模型采样。最终回复只汇报本组成果。
