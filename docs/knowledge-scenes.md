# 首批场景卡 · 发布审核记录

[可导入 JSON](../backend/seed/knowledge-scenes.json) 含 12 张场景卡，覆盖 6 个主题。30 个角色共用，不新增前台长文。[本机已发布](knowledge-release.md)，全部 12 张卡当前为 v3。其他环境启动时不会自动导入。按[后台说明](knowledge-admin.md)先在隔离环境预览批量导入，再逐条试搜、检查来源并决定是否启用。本机无需重复导入。

## 内容核对记录

Codex 逐条查阅下列公开资料，按中文对话场景改写。示例、短语、限制和业务约定由项目补充，机构没有审核这些卡片。经用户授权，Codex 通过项目管理员接口逐条复核、修订和发布，后台保留版本与账号记录。此次属于 AI 内容审核，未经过临床专业人员或第三方认证。内容用于一般沟通与自助，不作诊断、治疗或劳动权益判断。

| 卡片 | 参考资料 | 核对要点 |
| --- | --- | --- |
| 躺下又在回放白天的对话 | [NHS Every Mind Matters · Tackling your worries](https://www.nhs.uk/every-mind-matters/mental-wellbeing-tips/self-help-cbt-techniques/tackling-your-worries/) | 暂存担忧，留到白天再处理 |
| 临睡前怕明天漏事 | [NHS Every Mind Matters · Tackling your worries](https://www.nhs.uk/every-mind-matters/mental-wellbeing-tips/self-help-cbt-techniques/tackling-your-worries/) | 把可处理的担忧变成有时间的下一步 |
| 临时加活时说清能接多少 | [西澳 CCI · How to Say No Assertively，第 6 单元](https://www.cci.health.wa.gov.au/-/media/CCI/Consumer-Modules/Assert-Yourself/Assert-Yourself---06---How-to-Say-No-Assertively.pdf) | 简短拒绝，可改期再提替代时间 |
| 下班后约定消息回复时间 | [UC Davis Health · How to set boundaries and why it matters for your mental health](https://health.ucdavis.edu/blog/cultivating-health/how-to-set-boundaries-and-why-it-matters-for-your-mental-health/2024/03) | 说明可联系时段，紧急联络按实际约定 |
| 争执后怎么重新开口 | [明尼苏达大学 Crookston · Conflict Resolution](https://crk.umn.edu/counseling-services/conflict-resolution) | 双方同意再约时间，尊重拒绝 |
| 说出不满又不指责对方 | [爱荷华大学 · I Statements](https://conflictmanagement.org.uiowa.edu/i-statements) | 具体事件、自己的感受和请求 |
| 任务太大时找到第一步 | [西澳 CCI · Practical Strategies to Stop Procrastination](https://www.cci.health.wa.gov.au/-/media/CCI/Mental-Health-Professionals/Procrastination/Procrastination---Information-Sheets/Procrastination-Information-Sheet---04---Practical-Strategies-to-Stop-Procrastinating.pdf) | 拆小任务，找到可执行的起点 |
| 怕做不好时先试写一版 | [西澳 CCI · Practical Strategies to Stop Procrastination](https://www.cci.health.wa.gov.au/-/media/CCI/Mental-Health-Professionals/Procrastination/Procrastination---Information-Sheets/Procrastination-Information-Sheet---04---Practical-Strategies-to-Stop-Procrastinating.pdf) | 限时尝试，草稿情境为本项目示例 |
| 考场紧张时，先做有把握的题 | [乔治城大学 · Test Anxiety](https://studenthealth.georgetown.edu/health-issues/stress-anxiety-depression/test-anxiety/) | 仅在允许返回时先易后难 |
| 面试准备先挑一个能证明能力的例子 | [英国 National Careers Service · The STAR method](https://nationalcareers.service.gov.uk/careers-advice/interview-advice/the-star-method) | 从岗位要求选择真实事例 |
| 分不清委屈和生气 | [新罕布什尔大学 · Recognizing Emotions](https://www.unh.edu/pacs/recognizing-emotions) | 尝试更精确的情绪词，可并存 |
| 第一次把感受写成三栏 | [项目三栏日记，参考 NHS · Thought record CBT exercise 的前三项简化改编](https://www.nhs.uk/every-mind-matters/mental-wellbeing-tips/self-help-cbt-techniques/thought-record/) | 沿用项目原有三栏，非完整七项练习 |

## 本机发布验收

- 复查上述 10 份公开来源及 12 张卡的对应范围。逐条比对数据库 v1 和原导入文件，确认没有管理员并发修改。生成 v2 修订稿，逐张验证草稿试搜与正式检索隔离，再按六个主题分批启用为 v3。每张卡均有两次草稿记录及一次发布记录。重复导入预览全部跳过。
- 睡前思绪排除饮食、服药等无关需求。职场沟通区分拒绝任务、报酬核算和私人联系。冲突修复增加拒绝再联系、害怕联系及受伤害线索的排除词。任务启动缩小到可拆解、可修改的活动。考试和面试排除身体不适、不能返回的题型和招聘方场景。情绪识别减少替他人判断和软件推荐的误选。
- 通过本机管理员试搜接口核对 48 条正例，每张卡 4 种说法，首选条目、版本、示例和提醒全部符合预期。39 条对照没有误选场景卡，其中 23 条无匹配，15 条跳过，1 条关于明天待办的问法命中原有睡前清单长文。
- 使用正式库只读事务，对 30 个角色逐一试搜每张卡的一条问法，360 次均选中对应的 v3。公开列表仍为 18 篇，旧文章的 10 个字段逐行一致。检索统计未写入试搜数据，发布验收时暂无真实反馈。
- 后端 837 项通过。普通和流式聊天使用隔离数据库及模拟模型验证了工作加活卡在草稿、启用、停用时传给模型的参考内容。合成问题仅验证分流和检索，未对真实模型生成的最终回复打分。排除词仍可能漏掉其他表达。

## 初期回归记录

[测试用例](../backend/tests/test_knowledge_workflow.py)中的 SCENE_CASES 为每张卡保留 3 种问法和 1 个排除例。使用临时 SQLite，保留旧库 18 篇和一处手工编辑，走真实导入、试搜和审核接口。小窝首轮，关闭模型。

- 初次 24 条正例有 9 条在检索前被跳过。补充末句直接问法识别后全部命中，另修正把“他教我……”当作请求的情况。
- 后加 12 条口语表达首次命中 9 条。补齐简短拒绝、协商问法和应聘别称后，将全部用例固定为回归集。
- 最终单卡预览和全部启用后，均为 36/36 正确首选。启用后 36 条均保留示例及提醒，12 个排除例均未选入场景卡。另验证转述、抱怨、拒绝、代写跳过，点名情绪日记仍优先原文。
- 这些是经过调试的合成样例。排除例只检查不选中场景卡，不能证明所有长文相关。短语匹配仍会漏掉未覆盖的说法，无法据此推算真实对话效果。

在 backend 下执行 `.\.venv\Scripts\python.exe -B -X utf8 -m pytest -q tests/test_knowledge_workflow.py` 可在临时库复测。回退与发布前备份见[定版记录](knowledge-release.md)。
