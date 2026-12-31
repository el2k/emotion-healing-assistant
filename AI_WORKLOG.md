# 多 AI 开发记录

> 用途：让不同 AI 在同一代码仓中接续工作时，知道谁做过什么、依据是什么、验证到哪一步，以及还有什么不能视为已完成。
>
> 最近整理：2026-12-22
> 当前基准提交：`52b7bf2`（其后工作区存在多批未提交改动）  
> 维护方式：每个 AI 开工时登记任务，收尾时追加实际文件、验证结果和遗留问题；不要倒填或猜测归属。

## 知识库 Git 同步 · Codex

从 `28a1499` 干净工作区开始。范围为发布内容快照、审核导出、启动同步、冲突保护、跨环境验证与文档。

完成 knowledge_documents、knowledge_sync、sync_knowledge.py、knowledge-published.json、models、database、knowledge 与 admin_knowledge 路由、Knowledge.vue、测试及同步说明。backend 下运行 .venv/Scripts/python.exe -B -X utf8 -m pytest -q --tb=short 全量 844 项通过，Docker 构建、独立 SQLite 与 PostgreSQL 复测通过。备份后更新本机 app，首次对齐 30 条，原数据和 36 条历史一致。运行 check 和 export 均无待处理项。操作、冲突处理和回退见[跨环境同步](docs/knowledge-sync.md)。未推送远端。

## 首批场景卡上线审核 · Codex

基于 `05c1c7b` 与本机未提交的知识库升级、定版和反馈改动。用户已授权 Codex 承担原人工审核步骤。范围为 12 张现有草稿的来源复核、排除条件、试搜、分批审核启用与记录，保留原有修改。

已修订 backend/seed/knowledge-scenes.json、semantic_understanding/rules.py、test_knowledge_workflow.py 和知识库文档、AI_HANDOFF。backend 下运行 .venv/Scripts/python.exe -B -X utf8 -m pytest -q --tb=short，837 项通过。完成 Docker 构建、备份目录校验、仅更新 app、逐卡保存并审核发布。正式库 12 张卡均为 v3，18 篇原文未变。48 条正例、39 条排除及 360 次跨角色试搜均符合预期。未消耗模型额度。备份与停用方法见[定版记录](docs/knowledge-release.md)，真实反馈尚为空。

## 知识库定版与反馈 · Codex

从 `05c1c7b` 加未提交的升级预演成果继续，保留已有修改。核对 Docker 实际库和备份，定版知识库，增加按主题汇总的检索反馈。

已更新 models、chat_service、knowledge_topics、tracer、chat 与 admin_knowledge 路由、Knowledge.vue、TraceDrawer.vue、KnowledgeInsights.vue、config、test_config_secret、test_knowledge_workflow、README、AI_HANDOFF 和知识库文档。backend 下执行 .venv/Scripts/python.exe -B -X utf8 -m pytest -q --tb=short，835 项通过。生产构建、隔离浏览器及最新备份 PostgreSQL 预演通过。停写并复核备份后 docker compose up -d --no-build --no-deps --wait app，健康检查通过。管理员接口仅导入 12 张草稿，线上试搜与草稿试搜隔离。未启用、未调用模型。现场状态、恢复限制和后续见[定版记录](docs/knowledge-release.md)。

## 知识库升级预演 · Codex

从 `05c1c7b` 干净工作区开始。只读核对目标知识表，在本机隔离副本验证升级、导入和回退，复核误选。

更新 knowledge_topics、knowledge_retrieval、semantic_understanding/rules、knowledge-scenes.json，修正混合问题优先级和场景误选。调整 database.py、backup_data.py、migrate_to_pg.py 的备份选表及迁移顺序。新增 test_knowledge_transfer，扩展 test_knowledge_workflow，更新 README、AI_HANDOFF 和知识库文档。后端全量 833 项通过，git diff --check 通过。目标连接失败后改用本机历史备份，未触碰正式库，未调用模型。PostgreSQL 17.12 实例验证、命令、限制及回退见[升级预演](docs/knowledge-upgrade.md)。

## 知识库第三阶段 · Codex

在本地第二阶段成果上准备 12 张可导入草稿，核对来源、正反例和混合检索，只使用隔离库，不向共享库写入。

完成 backend/seed/knowledge-scenes.json、semantic_understanding/rules.py、test_knowledge_workflow.py 和相关说明。36 条正例首选正确，12 条反例未误选场景卡，全量 830 项通过。来源、限制、后续审核见[场景卡验收](docs/knowledge-scenes.md)。

## 知识库第二阶段 · Codex

基于 `f0a9c60` 与未提交的第一阶段工作区继续。原有检索、角色权限、轨迹、测试和文档改动全部保留。本阶段处理内容管理、试搜、版本、导入及隔离验证。

完成 models、admin、admin_knowledge、knowledge、dialog_flow、knowledge_retrieval、knowledge_topics、Knowledge.vue、KnowledgeSearch.vue、KnowledgeDetail.vue 和相关测试，更新 README、AI_HANDOFF 和计划。后端 829 项通过，生产构建、临时 SQLite 迁移、Chromium 操作流程和窄屏检查通过。本地 dist 已同步。未连接共享数据库或调用模型。详细行为、命令与回退见[内容管理说明](docs/knowledge-admin.md)。

## 知识库第一阶段 · Codex

从 `f0a9c60` 开始，已核对远端 main，初始工作区干净。范围为聊天检索、意图与轨迹、离线回归及结果记录。使用临时库与模拟模型。

已完成 chat_service、dialog_policy、knowledge_retrieval、knowledge_topics、semantic_understanding/rules、TraceDecision.vue、TraceDrawer.vue 及 test_knowledge_retrieval.py 的修改。运行后端专项和全量 pytest，分别 42、826 项通过，前端构建与 git diff --check 通过。已更新本机 dist。未连接共享库、调用付费模型或部署。见[新旧对照、验证命令、局限与回退](docs/knowledge-results.md)。后台内容管理和新增场景卡待做。

## 知识库换机计划 · Codex

基于 `ada5585`，开始时工作区干净。新增[知识库换机方案](docs/knowledge-plan.md)，更新 AI_HANDOFF.md 和本台账。按方案在 backend 运行 `python -B -X utf8 -m pytest -q tests/test_admin_knowledge.py tests/test_dialog_policy.py tests/test_role_release.py`，现有基线 308 项通过，保留 pytest 依赖警告。业务代码与共享数据库保持原状，第一阶段待实施。撤销本次文档改动即可移除计划入口。

## 角色管理定版 · Codex 完成

基准 39b629f 及原工作区第十、十一轮改动。已完成 A/B/C 验收、两版冻结及实测，定版扩至 30 人。详见[定版说明](docs/role-release.md)，含数据口径、复核命令与回退开关。更新 backend/app 下配置、admin 路由、response_focus、role_styles、turn_plan、dialog_policy、dialogue_engine、chat_service、llm_reply 和语义规则，调整 .env.example、backend/tests、Prompts.vue、TraceDecision.vue、ResponseFocus.vue 与交接文档。第十一轮试验、清单与离线脚本位于 docs/teleagent-round11。

结果为后端 784 项、全角色离线对照 1,560 次、私有输入决策回放 360 次、前端构建通过。已同步本机静态页面。保留依赖和构建体积警告。真实模型对照限原六人，最终修补没有追加真实生成，未做真人评分或远程部署。

## 第十一轮角色对话 · 开工

从 main / `39b629f` 的第十轮采样后修补工作区继续，保留已有改动。由 Codex 留存对照、处理无依据推断和生成后检查，TeleAgent 三组分开做表达设计、代写审计和独立评审材料。不重复使用上轮采样额度。

已完成[三份任务书和可移植对照](docs/teleagent-round11/README.md)。新增 reply_grounding.py、test_round11_grounding.py，修改 config.py、.env.example、llm_reply.py、chat_service.py 和 TraceDecision.vue。新检查由 REPLY_GROUNDING_ENABLED 控制，默认关闭。另在 semantic_understanding/rules.py 补独立安静请求。24 项专项、737 项后端全量和前端构建通过。131 条旧模型输出仅 3 条命中新检查，覆盖有限。三组未执行，候选未冻结，未采样、未部署。

## 第十轮角色对话 · 真实采集和 AI 自评

Codex 按用户授权完成 144 条对照。[实测结论](docs/teleagent-round10/实测结论.md)附限制和复核命令。qwen4-max 免费额度耗尽，两版正式采样均使用项目已启用的 qwen4-35b-a3b，292 次调用、181,319 tokens。collect_live.py、verify_sample.py、score_trial.py 负责隔离采样、验真和本地报告。AI 自评新版 7 胜 7 平 10 负，剔除含模板的整组后各 5 胜 5 平，身份 18/24 → 19/24。一例模型高风险疑似误报，保留安全路由。维持六人试点。

采样后更改 turn_plan.py、llm_reply.py、personas.py、test_round10_attention.py。补代写省略名词、收件人问句与兜底说明，合成及回放验证通过，后端 713 项通过。未改冻结副本、未复采、未部署、暂无真人评分。工作区代码已晚于实测版。

## 第十轮角色对话 · Codex 承接三组任务

按用户指示由 Codex 承接 A、B、C。开工时远端仍在 `39b629f`，保留接手复核的八个未提交文件。先写对照并审计真实管线，再集成六人设计。完成离线验收并冻结版本后才制作新题，出题与实现同源的限制须在评审中披露。

实际交付见[总览](docs/teleagent-round10/README.md)。A/ 的 36 个设计例与 attention.json 已检查，六人顺序和指令合入 response_focus.json。B/ 首轮 7 次候补与 2 次主规则误命中保留在 before.json，role_attention.py 和 response_focus.py 补转述时间词、偏好排除与条件语气，test_round10_attention.py 新增 5 项。compare_design.py 核对提示选中项。420 次开关比较复跑无硬失败；10 次混合情绪保守漏选保留。703 项后端测试通过，72 条旧输入回放不变量通过。冻结 r9/r10 文件 118/119 个。

冻结后完成 C/ 本地题库、逐轮依据、两阶段网页和三阶段空表。38 项离线占位检查通过，题面及运行目录不随 Git 迁移。实现与出题者相同，未做到独立出题，未新增模型调用、真人评分或部署。后续需获本轮授权再适配采样和实测。

## 第十轮角色对话 · 接手复核

Codex 从 main / `39b629f` 的干净工作区继续。已核对第九轮 118 个基线文件和第十轮原有 19 项测试。当前提交只有任务书，尚未看到 A、B、C 的交付。先独立复核替补线索的归属、否定和省略，不代填其他组成果。

本次修改 role_attention.py、response_focus.py、ResponseFocus.vue、test_round10_attention.py 和第十轮 freeze.py。对未加引号的第一人称转述、前句本人后句他人、反语、词义误判和被否定的进展增加保护。原场景与候补共享的归属保护不受 ROLE_ATTENTION_ENABLED 控制。后台轨迹沿用原有字段。换机恢复优先校验工作区，必要时只读本地交接提交。更新 AI_HANDOFF.md、[换机说明](docs/teleagent-round10/README.md) 和本台账。

40 项专项、698 项后端测试和前端构建通过，仍有 pytest 依赖和构建体积警告。72 条旧输入回放不变量通过。空目录重建 118 个第九轮文件，统一换行后与原存档一致，模拟损坏被拒绝。未冻结第十轮、未调用付费模型、未部署。另一台电脑的进度需以实际分支和交付文件核对。

## 第十轮角色对话 · 换机节点

Codex 在 5344bd6 上已有的第八、九轮工作区继续开发，使用第九轮采样后修补版作为对照。新增 role_attention.py、response_focus.json 的 attention 顺序、ROLE_ATTENTION_ENABLED、ResponseFocus.vue 的选用线索和 test_round10_attention.py。保留所有上轮未提交内容。第十轮进度、三个任务书与下一步在[换机说明](docs/teleagent-round10/README.md)。

677 项后端测试通过，前端构建通过。第九轮 72 条存档输入仅做离线回放。模拟换机时只复制可纳入 Git 的源文件，恢复并核对第九轮 118 个文件，第十轮专项 19 项通过。尚未收到第十轮三组交付，未新增付费采样，未部署。关闭 ROLE_ATTENTION_ENABLED 可单独停用新选择逻辑。

## 第九轮角色对话

Codex 验收了 TeleAgent A 组行为设计、B 组重复分析、C 组独立题库，在六人试点接入按情境选择的角色接法、受限重写与管理端轨迹。[实测结论](docs/teleagent-round9/实测结论.md)记录 144 条可见回复，AI 匿名评审 11 胜、7 平、6 负，身份猜对 22/24 → 21/24。采样后修补可行性、用户改口、部分认同和代写边界。658 项后端测试及前端构建通过，未再次采样，未部署。继续工作见[第九轮接手说明](docs/teleagent-round9/README.md)。

## 第八轮角色对话

Codex 从 5344bd6 开始接入六人接话方式与口吻分离、顾虑判断、见闻归属、统一表达指令、管理端推演与轨迹。624 项后端测试及前端构建通过。第七轮 72 条存档输入的离线回放中，3 次过早求助改为倾听，随后 6 次明确求助保留。

Codex 已验收 TeleAgent A 组口吻、B 组反例、C 组盲评材料，调整口吻和规则后冻结两版。[第八轮实测](docs/teleagent-round8/实测结论.md)采集 144 条，AI 匿名评审 8 胜 9 平 7 负。随后修复拒绝范围、跨句顾虑、见闻、自行纠正和提前支招兜底。638 项后端测试通过，792 次审计无硬失败。修补后仅离线重放，未部署。

## 第七轮角色对话

Codex 已完成第一批上下文判断、日常闲聊角度、意愿保护及轨迹标签。571 项后端测试和前端构建通过。未部署或付费采样。以上为集成前记录。

第七轮三组已复核，A 修改后集成，B 未全量采用，C 四题已完成两版 144 条实采。AI 评审 9 胜 7 平 8 负。采样后修复复句校验、用户自行改口时的错误认错和并列选择识别。590 项后端测试通过，前端构建通过，补丁未另行付费采样或部署。见[第七轮验收](docs/teleagent-round7/实测结论.md)。

## 第六轮角色对话

Codex 复核 TeleAgent 的三项交付，编辑六张认知规则表，接入共用对话决策、事实检查、轨迹和管理端多角色对比。B 组示范保留作开发回放。修复 C 组工具对纯降级样本的漏报。549 项后端测试与 144 轮旧策略回放通过。测试容器实测两轮六角色对比，更新本机应用后健康检查通过。集成时未追加付费采样。详见[第六轮说明](docs/teleagent-round6/README.md)。

2026-12-24 Codex 在独立临时库对照开关两侧，共采 144 条千问真实回复。按 24 组三轮对话做匿名 AI 评审，新版 9 胜、6 平、9 负。两版角色猜对数均为 21/24，未计入真人评分。建议暂缓扩围。详见[实测结论](docs/teleagent-round6/实测结论.md)。未修改运行中服务。

## 2026-12-23 第五轮角色对话

Codex 集成 TeleAgent 的 A、B 角色卡和 C 离线评审页，调整七张疗愈卡，修正初次见面距离、日常分享和倾听意图冲突，轨迹增加意图调整说明。六组、36 条应用回复已在独立临时库采集。35 条模型回答，1 条触发建议限制后使用备用回答，未补抽。538 项后端测试通过，144 轮离线回放无策略偏差。本机 Docker 已重建，健康检查通过。真人结果待收集，详见[第五轮说明](docs/teleagent-round5/README.md)。

第一位评审随后交回六题完整评分。已逐项核对原文、映射及运行记录，结果与原评分存放在本机 docs/teleagent-round5/pilot/private/review_1。双人汇总状态为 partial_review，未发起新的付费请求。

## 1. 记录口径

### 1.1 归属等级

| 等级 | 含义 | 可以怎样写 |
| --- | --- | --- |
| A · 工具元数据明确 | Git Committer、会话导出或工具日志明确出现 AI 产品名 | 「该工具被记录为 Committer」，不扩大为「全部成果均由其独立完成」 |
| B · 当事记录明确 | 当事 AI 或操作者在当时补记，并能对应会话、文件和验证结果 | 「本次会话完成以下改动」，同时保留证据路径 |
| C · 只能确认成果 | 能确认提交、文件或文档内容，但没有 AI 身份证据 | 「AI 归属未确认」，不得按提交作者或文件风格猜测 |
| D · 非开发贡献者 | 运行时模型、开源依赖、研究参考、素材工具 | 不登记为开发 AI；只在需要时列为技术或素材依据 |

### 1.2 强制规则

1. `Author` 是提交作者，`Committer` 是提交执行者，两者都不自动等于代码的唯一创作者。
2. AI 产品、客户端和底层模型分开记录；不知道就写「未知」，禁止根据记忆或名称补全。
3. 「代码已出现」「测试已通过」「页面已验收」是三个不同状态，不得互相替代。
4. 工作区可能同时存在其他 AI 或人工改动。每次开工、收尾都运行 `git status --short`，只认领自己实际修改的文件。
5. 测试写明实际执行的命令和结果；文档中历史声明必须标为「历史记录声明」，不能写成本次复验。
6. 不写入密钥、真实用户聊天原文、个人隐私或受限制材料。截图和日志也应先检查内容。
7. 新记录追加到对应工作流和会话日志中，不随意改写其他 AI 已完成的历史条目；纠错需注明日期与依据。

## 2. AI／工具名录

| 名称 | 已确认作用 | 归属依据 | 边界 |
| --- | --- | --- | --- |
| Trae / `trae-solo-agent` | 最初两次提交中，被 Git 记录为 Committer：初始化 FastAPI + Vue3 项目，以及调整 VRM 全身取景和视线目标 | 提交 `3dabb97`、`e38e705` 的 Committer 元数据 | 不据此推断全部代码、美术或文档均由其独立创作 |
| 未具名 3D AI | `AI_HANDOFF.md` 中存在可直接交给 3D AI 的精修任务；当前也有模型、动作和渲染代码的阶段成果 | 交接文档与工作区文件 | 没有产品名、会话编号和完整验收记录，不能具体署名，也不能记为精修完成 |
| 未具名对话 AI | `AI_HANDOFF.md` 中定义 D0/D1 及后续 D2/D3；工作区已出现行为决策、独立记忆等不同阶段的实现 | 交接文档、实施单与工作区文件 | 归属与最终完成度仍需各会话补记，不能统一归给某一个 AI |
| TeleAgent（本次会话） | 整理本记录；重构 `frontend/src/views/Personas.vue` 的角色广场 UI | 2026-12-21 当前会话及最终差异 | 仅认领本文件、`AI_HANDOFF.md` 的协作入口和广场页面；验证结果见会话条目 |
| 其他历史 AI | 可能参与了后续多功能开发，但现有资料不足以确认 | 无可靠身份证据 | 统一标为「AI 归属未确认」，不填写猜测名称 |

### 不应误列为开发 AI 的名称

- README、模型池中的通义千问、DeepSeek、智谱 GLM、Kimi、MiniMax，以及 OpenAI 兼容接口配置，属于产品运行时模型或接口示例，不是其参与代码开发的证据。
- Three.js、three-vrm、VRMA、Blender、VRoid Studio 等属于渲染、动作、建模或素材工具，不是开发 AI。
- Generative Agents、RoleLLM、CharacterEval 是对话设计的研究参考，不是本仓库开发贡献者。

## 3. 提交时间线

下表记录提交说明所述的主要成果，不代表逐行审计结论。所有提交的 Author 均为 `el2k`；只有前两次的 Committer 明确显示 `trae-solo-agent`，其余不能据此判断 AI 身份。

| 日期 | 提交 | 主要成果 | AI 归属 |
| --- | --- | --- | --- |
| 2026-10-30 | `3dabb97` | 初始化情绪疗愈助手：FastAPI、Vue3、角色对话及基础功能 | Trae 被记录为 Committer；创作比例未确认 |
| 2026-10-30 | `e38e705` | VRM 相机改为全身入镜，微调视线目标 | Trae 被记录为 Committer |
| 2026-11-02 | `630137c` | 心理疗愈室、情绪知识库、陪伴策略、积分和编辑器等 | 未确认 |
| 2026-11-10 | `ada7efd` | 测测专区、可观测性、LLM 模型管理和安全加固 | 未确认 |
| 2026-11-10 | `6716770` | Docker 部署配置，角色立绘纳入版本管理 | 未确认 |
| 2026-11-10 | `2a7421d` | 角色卡外置、提示词在线编辑、热生效与版本恢复 | 未确认 |
| 2026-11-11 | `344c075` | 单角色 Markdown 编辑、命令行聊天及容错 | 未确认 |
| 2026-11-12 | `fb173f2` | Agent 链路追踪，以及相关知识检索、数据库和测试隔离调整 | 未确认 |
| 2026-12-11 | `50b023b` | 删除旧 `Admin.vue` 管理页组件 | 未确认 |
| 2026-12-11 | `2706d08` | 高危情绪识别、危机引导、核心服务与并发积分等重构 | 未确认 |
| 2026-12-18 | `52b7bf2` | 积分、媒体、论坛服务重构，LLM 断路器及模型许可完善 | 未确认 |

复核命令：

```powershell
git log --all --reverse --date=iso-strict --pretty=fuller --shortstat
git show --format=fuller --name-status --shortstat <commit>
```

## 4. 未提交工作流与接续状态

这些成果存在于当前工作区或交接文档中，但不能统一归入某个已命名 AI。后续负责者应在完成实际验收后补充会话条目。

### A · 3D 形象与动作

- 已有：晴夏 VRM、Blender 场景、设定图／三视图／网页图、缩略图、三段 VRMA、动作许可、Blender 脚本，以及 `VrmGirl.vue`、`vrmRig.js`、`vrmMotion.js`、`vrmPerformance.js` 等阶段改动。
- 当前判断：已有可交互阶段版本，不等于精修完成。
- 待接续：近景面部、头发、侧面领口、实机三视图、动作与切换验收、许可和回退方法。
- 入口：`docs/avatars/README.md`。

### B0／D0 · 对话基线

- 已有：回归范围、多轮测试案例和试点角色 `yui`／`nuan`。
- 当前判断：实施单声明交接时五项既有回归通过，但该声明不等于后续会话已复验。
- 入口：`docs/role-dialogue.md`、`docs/dialogue-cases.json`。

### B1／D1 · 共享行为决策

- 已有：`dialog_policy.py`、聊天服务接入、角色行为模板、违规回复降级、SSE 缓冲和相关测试文件。
- 当前判断：未提交实现已存在；各会话需补记实际测试结果和前后对话对照。
- 保护边界：高危识别与转介、原有计费事务不可破坏。

### B2／D2 · 角色独立记忆

- 已有：工作区出现按用户＋角色隔离的记忆服务、数据模型、检索／纠错／删除与开关等实现及测试草稿。
- 当前判断：进行中；路由、迁移、全量回归和多轮对话效果以负责会话的最终实测为准。

### B3／D3 · 情境示范与盲测

- 已有：实施单规定原创示范、盲测、版本对照和可选微调方向。
- 当前判断：未见完整示范库、盲测原始结果和评估报告，不记为完成。

### C · 全站工作台与角色广场 UI

- 既有工作：`WorkspaceShell.vue`、`WorkspaceNav.vue`、`BrandMark.vue`、`ConversationList.vue` 等全站工作台重构，以及多个页面的样式调整，AI 归属未确认。
- 本次会话范围：只重构角色广场 `Personas.vue` 和协作记录，不改动其他 AI 正在推进的对话、记忆、3D 与后端逻辑。
- 本次目标：以现有 30 张本地角色立绘为视觉中心，重做热门角色、分类与搜索、角色卡、状态反馈和安全提示；保持普通聊天创建与 3D 跳转行为不变。

### D · 部署、迁移与数据基础设施

- 已有：模型种子 JSON、备份脚本、Compose 挂载、PostgreSQL 兼容修复等未提交改动。
- 当前判断：归属未确认；验证状态和迁移注意事项需由实际执行会话补记。

## 5. 本次会话记录

### 2026-12-21 · TeleAgent · 多 AI 记录与角色广场视觉重构

- 开工基准：`52b7bf2`；开工时已存在大量其他未提交改动，不纳入本次认领。
- 目标：建立可追溯的多 AI 协作记录；将角色广场从通用白卡片改为精细原画图鉴。
- 非目标：不修改角色数据、聊天 API、安全策略、计费、3D 模型和其他业务页面。
- 计划修改：`AI_WORKLOG.md`、`AI_HANDOFF.md`、`frontend/src/views/Personas.vue`。
- 实际修改：与计划一致；未改角色数据、后端接口、安全策略、计费、3D 模型和其他业务页面。新 commit：未提交。
- 设计方向：暖白纸感底色、墨绿正文、低饱和金色画框细节、大幅立绘、作品集式衬线标题、轻量位移与透明度过渡；移动端保留完整阅读和操作。
- 完成内容：建立归属证据分级、11 次提交时间线、A/B/C/D 工作流状态和后续 AI 记录模板；广场重做热门原画画卡、分类计数、搜索、大幅立绘图鉴、加载骨架、失败重试、空结果、图片回退、安全说明、键盘焦点和减少动态效果适配。
- 构建验证：在 `frontend/` 实际执行 `npm run build`，首轮与视觉修正后均通过，726 个模块完成转换；保留现有 ECharts、VrmChat 大 chunk 警告，本轮未把警告当作通过项隐瞒。
- 浏览器验证：实际执行 `python .temp/persona_ui_audit.py`，使用本机 Edge、隔离接口数据和本地角色素材；本地角色池共 30 张立绘，其中 7 位心理疗愈室专家按既有入口规则不进入广场，本页覆盖其余 23 位。1440×1050 与 390×844 均无横向溢出，23 张广场角色卡、6 张热门卡正常，23/23 张广场立绘 `naturalWidth > 0`；搜索「柚子」得到 1 位，游戏分类得到 11 位，空结果恢复、失败状态、重试入口、键盘聚焦、移动端搜索位置均通过；桌面和移动端无脚本错误。疗愈室的 7 张立绘不属于本页面验收范围。
- 视觉复核：修正浅色立绘上的热门序号对比、热门卡副标题衬底、分类计数对比和移动端标题断行；复查未见严重遮挡、错位或裁切。长页初截图的后段空图已确认是懒加载截图时机问题，主动加载后全部素材通过。
- 数据边界：页面验收使用模拟接口，不登录真实账号、不创建真实会话、不修改数据库；未把接口模拟写成真实后端联调。
- 部署状态：未重建或重启正在运行的 Docker 应用，避免打断其他 AI 的并发工作；源码与前端构建产物已生成，运行中的 8000 端口需在统一验收后再发布。
- 回退方法：先保留当前差异，再只反向应用本次广场与文档改动；不要直接整文件检出 `Personas.vue`，因为本轮之前它已有其他未提交的 PageHeading 适配。本次未生成可独立执行的回退 patch，实际需要回退时必须先由维护者确认差异边界并生成补丁。
- 遗留：真实登录态下的聊天创建和 3D 跳转未做端到端点击；本次未运行后端测试，因为未修改后端。后续 AI 仍需按模板补记各自会话与实测证据。
- 收尾状态：`main` 比 `origin/main` 超前 1 个提交；本次只认领上述 3 个文件，工作区仍有其他 AI／人工的对话、记忆、示范、3D 与全站 UI 未提交改动。目标文件差异检查无空白错误，本轮临时 Vite 预览进程已停止。

## 6. 后续 AI 开工／收尾模板

每个 AI 复制以下模板块，追加到本文件末尾。一次独立任务一篇；同一任务延续时可更新原条目，但要保留实际验证历史。

```markdown
### YYYY-MM-DD · AI 产品／客户端 · 任务名

- 记录 ID：YYYYMMDD-任务简称-序号
- AI 产品／客户端：未知时必须写未知
- 底层模型与版本：未知时必须写未知；不要把路由名当身份
- 会话证据：会话 ID、导出文件或操作者确认；没有则写无
- 操作者／交接人：
- 开始／结束时间：含时区
- 基准分支与 commit：
- 开工 `git status --short` 摘要：特别标出他人未提交改动
- 目标／非目标：
- 输入文档与素材版本：
- 计划修改文件：
- 归属证据等级：A／B／C
- 实际修改文件：只认领本次差异
- 新 commit：没有则写未提交；Author 与 Committer 分开记录
- 实际验证命令与结果：通过／失败数量、日志或截图路径
- 前后行为对照：没有实测则写未验证
- 安全与计费影响：是否涉及；涉及时给出专项验证
- 已知缺陷／未覆盖场景：
- 回退方法：
- 下一步／接收人：
- 收尾 `git status --short` 摘要：注明是否仍有并发改动
```

### 3D 资产额外字段

素材来源、作者、许可、可修改与再分发范围、源文件路径、候选 VRM 路径、SHA-256、同机位对比图、动作／切换实测和未达设计图部分。

### 对话与记忆额外字段

试点角色、案例集版本、普通／SSE／模板降级结果、跨角色与跨用户隔离、危机分支、计费事务、至少一组多轮前后对照，以及盲测原始结果位置。

### 2026-12-22 · Codex · 本机独立验收

- 基准 `52b7bf2`，main 比 origin/main 超前 1 个提交。开工和收尾均有多批未提交改动。按工作流 A、B、C 验收，TeleAgent 本人记录的范围见第 5 节。其他实现归属未确认。
- B 级记录。本次只认领本条台账、最近整理日期和 [验收报告目录](docs/acceptance-2026-12-22/README.md)内的报告、三张实机截图与两份测试输出。探针及构建产物在本机 .temp。未提交，未改业务代码或部署。回退时只撤本条、日期及该验收目录。
- 后端 pytest 329 通过，1 条警告。前端 npm run build 通过，有大文件警告。临时 SQLite 与 Playwright 验证普通聊天入口、3D 跳转、形象切换、草稿保留与拍手。对话普通及 SSE 均有独立反例。外部模型、真实扣费和线上环境未复验。命令、原始输出、资产哈希及优先级见报告。
- 广场主要流程通过，人数口径待修。晴夏在用文件与交接基线相同。对话暂缓全量发布，后续先处理事件误写与拒绝建议失效，再验证试点范围、用量记录和盲测。

### 2026-12-22 · TeleAgent · Codex 独立验收返工

- 记录 ID：20261222-acceptance-rework-01
- AI 产品／客户端：TeleAgent
- 底层模型与版本：未知（按台账口径不记录路由名）
- 会话证据：当前用户会话；无导出文件
- 操作者／交接人：用户提出按 Codex 报告逐项返工
- 开始／结束时间：2026-12-22（本机时间）
- 基准分支与 commit：开工基准 main / `52b7bf2`；收尾期间出现并发提交 `768c64d`，其中已包含多数返工文件与新增回归。该提交不是本会话单独创建，归属未确认；当前工作区仍有本条台账、`backend/app/personas.py`、`backend/app/services/llm_reply.py`、`backend/prompts/personas.md` 等未提交差异，以及他人图片资源改动。
- 开工 `git status --short` 摘要：存在大量他人/历史未提交改动；本次只认领下列返工文件
- 目标：优先修复两个 P0（事件误写/误召回、拒绝建议失效），再返工试点白名单、降级用量、记忆读取开关、会话人数文案；保留原有验收条件
- 非目标：不发布全量角色，不做 3D 模型精修，不伪造人工盲评，不改动线上部署或真实用户数据
- 输入文档：`AI_WORKLOG.md`、`docs/acceptance-2026-12-22/README.md`、`dialogue.txt`、Codex 临时探针 `.temp/accept_dialogue.py`、`.temp/accept_browser.py`
- 归属证据等级：B（当前会话实际修改与验证）
- 实际修改文件：`backend/app/services/persona_memory_service.py`、`backend/app/services/dialog_policy.py`、`backend/app/services/llm_reply.py`、`backend/app/personas.py`、`backend/app/config.py`、`backend/app/services/chat_service.py`、`backend/.env.example`、`backend/prompts/personas.md`、`frontend/src/views/Personas.vue`、`AI_WORKLOG.md`；新增回归 `backend/tests/test_acceptance_p0.py`、`backend/tests/test_acceptance_followup.py`；恢复/调整既有测试 `backend/tests/test_features.py`、`backend/tests/test_dialog_policy.py`、`backend/tests/test_persona_memory.py`
- 新 commit：本会话未主动提交；并发提交 `768c64d` 已纳入多数返工文件，Author/Committer 归属按 Git 元数据另行核对，不在此猜测
- 先失败证据：P0 原始反例回归首轮 21 failed / 3 passed；后续项首轮 8 failed / 1 passed，包含雏田第三轮工具卡和疗愈角色原语料断言
- 修复后验证：P0 回归 26 passed；后续项 9 passed；完整后端 `.\.venv\Scripts\python.exe -X utf8 -m pytest -q --disable-warnings --tb=short` 为 362 passed / 1 warning；前端 `npm run build` 通过，保留大 chunk 警告；Codex 原始浏览器探针复跑通过，23 张立绘、6 张热门卡、桌面/移动布局、搜索/分类/重试、普通聊天与 3D 跳转、形象切换草稿保留、拍手动作均正常，同一用户两个会话显示“2 次会话”，页面脚本错误 0
- 前后行为对照：朋友/否定/假设/引述面试不再写入事件；“我没有取消面试”不再覆盖有效安排；问猫名不再召回面试；“别给我建议”等由 help/允许建议改为 listen/禁止建议与追问；“帮我写一句道歉的话”改为 help 且给出道歉句；“他没跟我说晚安”不再 close；“哈哈真倒霉”不再 celebrate；换话题讲天文不再固定小猫笑话；“你先去喝杯水”“要不你先去散步”“告诉我你现在在哪里”均被输出检查拦截；降级回复保留模型与 token 用量，普通/SSE 各只记录一次
- 安全与计费影响：危机固定模板、积分不足、断连不提交、并发只扣一次等既有回归保留并通过；未复验真实外部模型扣费或线上支付
- 已知缺陷／未覆盖场景：20 组独立盲评未执行，自然度仍未验收；3D 模型文件未变，精修未验收；记忆抽取仍保守，主要覆盖面试/工作等明确事实，复杂长句可能跳过；输出检查仍为规则启发式，可能误伤或漏判；受限流式仍缓冲完整正文，首字延迟代价保留；PostgreSQL、Docker、线上服务、实体手机和语音未复测
- 回退方法：只反向应用本次列出的返工差异；不要整仓检出。若需恢复全量试点，可单独把 `DIALOG_POLICY_PERSONAS`/`PERSONA_MEMORY_PERSONAS` 设为 `*`，但必须重新验收非试点角色
- 下一步／接收人：先由维护者确认是否发布柚子/小窝试点；随后补 20 组未用于示范的固定模型盲评，再决定全量推广；3D 精修另开任务
- 收尾 `git status --short` 摘要：仍有大量并发改动；本次未提交，未触碰其他 AI 的 3D、全站 UI、部署和数据基础设施文件

### 2026-12-22 · TeleAgent · 晴夏 v2 程序化候选

- 记录 ID：20261222-summer-v2-candidate-01
- AI 产品／客户端：TeleAgent
- 底层模型与版本：未知（按台账口径不记录路由名）
- 会话证据：当前用户会话；无导出文件
- 操作者／交接人：用户确认“可以”后开始程序化候选
- 开始／结束时间：2026-12-22（本机时间）
- 基准分支与 commit：main / `768c64d` 后工作区；正式 VRM 基线哈希 `80c2dfa0…`
- 目标：在不覆盖正式 VRM、不安装 VRM 扩展的前提下，产出可网页试装的晴夏 v2 候选、同机位对照和交接记录
- 非目标：不替换线上默认形象，不声称手工精修最终通过，不做人工美术雕刻，不改动对话/计费逻辑
- 输入文档与素材：`docs/avatars/README.md`、`tools/avatars/rebuild_summer.py`、`frontend/public/models/alice-chan-uniform.vrm`、Alice Chan CC BY-SA 4.0 许可
- 归属证据等级：B（当前会话实际生成与验证）
- 实际修改/新增文件：`tools/avatars/rebuild_summer_v2.py`、`docs/avatars/candidates/yui-summer-v2.vrm`、`docs/avatars/candidates/*.png`、`docs/avatars/README.md`、`frontend/public/models/alice-chan-LICENSE.md`、`AI_WORKLOG.md`
- 新 commit：未提交
- 候选哈希：`7e7b83e98d92ad77ba74fe01bb9d19dfcbafd4ff7494614fb58b4c2a2301d6dc`；大小 13,244,420 字节；正式 `yui-summer.vrm` 哈希未变
- 结构校验：196 节点、2 skin、192 关节、57 面部形态键、5 弹簧骨组、54 humanoid 骨骼、13 材质、14 图片，与正式版一致
- 网页试装：临时路由拦截 `avatar.vrm`，未写入正式 public；正式/候选近景、全身、挥手、拍手、跳跃、转身、切换后截图已生成；候选拍手/跳跃/转身/切回晴夏再切回候选通过，草稿保留，页面脚本错误 0；调试显示 18 表情、左右各 15 指骨、idle/talk/wave 资源
- 视觉复核：近景未见面部崩坏、眼嘴缺失、头发黑块或领口严重错位；全身未见四肢缺失、穿肩/穿领、裙装破面或鞋袜异常。该结论仅为严重可用性检查
- 已知缺陷／未覆盖场景：标准正/侧/背三视图未单独导出；眨眼、眼神、口型、语音未逐项实测；加载时间、帧率、内存未测；脸部拓扑、发束自然度、侧面领口仍需人工美术判断；候选未接入正式 builtInLooks
- 回退方法：候选独立存放于 `docs/avatars/candidates/`，删除或忽略即可；正式模型和页面加载逻辑未改。正式发布前必须同步署名、缩略图、白名单和回退版本
- 下一步／接收人：维护者决定是否进入手工精修或外部优质授权模型路径；若继续程序化迭代，应补标准三视图、表情/口型实测和性能记录
- 收尾 `git status --short` 摘要：仍有并发图片资源改动；本次只认领上述候选、脚本、文档和台账

### 2026-12-22 · TeleAgent · 晴夏 v2 覆盖正式模型与回退备份

- 记录 ID：20261222-summer-v2-formal-overwrite-01
- AI 产品／客户端：TeleAgent
- 底层模型与版本：未知（按台账口径不记录路由名）
- 会话证据：当前用户会话；用户先要求“覆盖之后试试，原先的版本备份一下”，随后在确认问题中选择“确认覆盖并复测”
- 操作者／交接人：用户
- 开始／结束时间：2026-12-22（本机时间）
- 基准分支与 commit：main / `768c64d` 后工作区
- 目标：备份原版正式晴夏 VRM，经确认后用 v2 候选覆盖正式文件，并复测正式入口
- 非目标：不改页面加载逻辑、不更新缩略图、不声称表情/口型/语音/性能已逐项验收
- 实际修改/新增文件：`frontend/public/models/yui-summer.vrm`、`docs/avatars/backups/yui-summer-formal-80c2dfa0.vrm`、`docs/avatars/candidates/formal-v2-*.png`、`docs/avatars/README.md`、`frontend/public/models/alice-chan-LICENSE.md`、`AI_WORKLOG.md`
- 新 commit：未提交
- 覆盖前备份：`docs/avatars/backups/yui-summer-formal-80c2dfa0.vrm`，SHA-256 `80c2dfa0408cc3638dcf02fc0403042a6751d63a50b928a2a7d65d5f9046583c`
- 覆盖后正式文件：SHA-256 `7e7b83e98d92ad77ba74fe01bb9d19dfcbafd4ff7494614fb58b4c2a2301d6dc`，大小 13,244,420 字节
- 复测：重建 `.temp/accept-ui` 后，网络请求确认 `yui-summer.vrm` 返回 13,244,420 字节；晴夏入口、近景/全身、挥手/拍手/跳跃/转身、切到初遇再切回、刷新后选中态和草稿保留通过；页面脚本错误 0；调试显示 18 表情、左右各 15 指骨、idle/talk/wave 资源
- 已知缺陷／未覆盖场景：`summer.webp` 缩略图未更新；标准三视图、眨眼/眼神/口型/语音、加载时间/帧率/内存仍未逐项实测；美术精修最终通过仍需人工判断
- 回退方法：`Copy-Item -LiteralPath '.\docs\avatars\backups\yui-summer-formal-80c2dfa0.vrm' -Destination '.\frontend\public\models\yui-summer.vrm' -Force`，随后重新构建/刷新并复测晴夏与初遇
- 下一步／接收人：若继续迭代，补缩略图、标准三视图、表情/口型实测和性能记录；若效果不达标，按备份回退
- 收尾 `git status --short` 摘要：仍有并发二维立绘/图片资源改动；本次只认领正式 VRM、备份、覆盖后截图、3D 文档、许可和台账

---

本文件是协作台账，不是成果宣传页。宁可写「归属未确认」「未复验」「进行中」，也不要用推测补齐历史。

> AI生成

### 2026-12-22 · Codex · 角色立绘重绘（B，当前会话）

- 开工基准 main / `768c64d`。范围为二维角色图片、展示验证及相关文档。已有台账、人设与对话代码、3D 文档与候选、旧概念图及根目录图片删除等差异均保留，不归入本次成果。

> AI生成
 
### 2026-12-22 · Codex · 角色卡工程与 VRM 协同开发

- 开工基准 main / `768c64d`。先验收返工基线，再分配独立文件给 TeleAgent。保留已有立绘、台账、对话、VRM 等未提交差异。负责角色卡运行时、联调、专业建模评估和验收。

### 2026-12-22 · Codex · 二维角色立绘重绘收尾

- 用户看过四格风格样图后选定清透日系动画，授权重绘全部 30 位。使用内置 imagegen 逐张生成。更新 `assets/personas/raw/*.jpg`（1254×1254）和 `backend/uploads/personas/*.jpg`（640×640）各 30 张，新增 `assets/personas/overview.jpg`、`assets/personas/prompts.md`，同步 README 与本台账。未提交。
- 验证：PowerShell 检查两套文件名及各 30 个不同哈希。运行 `py -3.12 -X utf8 .temp/portrait-redesign-check.py`（本地临时脚本，Vite 5197 代理本机后端图片，隔离登录及角色数据），Edge 1440×1050、390×844 均成功解码广场 23 张、热门 6 张、疗愈室 7 张和确认框头像，广场无横向溢出，搜索、分类、重试入口和键盘聚焦通过，无页面脚本错误。已核对总览和页面截图，未实测登录后的真实聊天、管理后台及线上环境。
- 收尾工作区仍有并发 VRM、角色卡、台账等差异，及既有旧图删除。回退可从 `768c64d` 仅取回上述两组同名 JPG，撤销本次说明和总览、提示词文件，保留其他工作流修改。

### 2026-12-22 · Codex · 角色卡、模型池与晴夏 2.1 收尾

- 延续基准 main / `768c64d`。开发期间出现 `00a23db` 和 `8854d7f` 两个并发提交。部分改动已被包含，提交归属未确认。此会话未执行 Git 提交或推送。
- B 级记录。Codex 在项目内通过 TeleAgent 桌面端分别选择 Qwen4-Max 制作两张 JSON 卡初稿，Kimi K3.1 Pro 制作 tools/role_eval 下 holdout、blind 和说明，Qwen4-Max 制作 tools/avatars/inspect_vrm.py 与 docs/avatars/vrm-audit-v2.md 初稿。仅确认界面模型选择。Codex 审核并修订卡片、检测脚本及报告。
- Codex 完成配置、情绪分析、对话策略和生成、角色卡运行时、模型调用、种子快照及显式导入、CLI 示例、后台占位文案、后端回归和离线 replay。读取千问控制台额度表，在原服务上用合成消息验证五个模型，保留原密钥及历史记录，未操作平台计费开关。仅重建并更新本机 compose app，健康检查 200，实查五个启用模型，停用偏好回退至 qwen4-max。
- backend 虚拟环境执行 python -X utf8 -m pytest -q --disable-warnings --tb=short，384 通过，1 警告。docker compose build app 通过。240 轮离线回放，连续逐字重复由 40 对降至 0 对。最后一批真实模型多轮联调 10 轮中有 1 轮模板降级。40 组匿名表未打分。未做真实用户扣款测试。项目已有 JWT 临时密钥警告。详见[配置、验证、回退和剩余问题](docs/roles-2026-12-22/README.md)。
- 调整 Blender 生成器、晴夏正式模型、许可和 2.1 编辑副本。核对来自 Alice Chan 制服版的 CC BY-SA 4.0 署名。8000 端口返回文件与候选哈希一致。静态检查 0 错误、0 警告、6 条信息。三视图、动作、切换和差距见[资产记录](docs/avatars/README.md)。
- 收尾 main 工作区仍有本次文档、角色卡晚安去重、测试、CLI、模型占位文案及许可等未提交改动。继续时先读 AI_HANDOFF.md，保留并发工作。

### 2026-12-22 · Codex · 全角色卡与提示词管理重构

- 开工 main / `8854d7f`。已有上轮模型、角色卡去重和文档未提交差异，予以保留。本次负责角色编辑、数据、决策与验收，TeleAgent 在独立暂存目录分组协作。

- TeleAgent 提交 care、cast、game 三组各 10 张独立草稿。Codex 逐组审稿，修正主语错位、过度承诺、同质化问候与示范，保留原有角色关联。迁移前备份为 `personas-20261222-154034-1087.md`。
- 已改 backend/prompts/personas.md、personas.py、admin 路由、配置、行为决策、角色卡运行时、示范检索、聊天管线及相关测试。默认 30 卡启用，角色事件记忆维持 yui / nuan。前端改 Prompts.vue、Chat.vue、VrmChat.vue。设计与实测见 [第二版](docs/role-cards-v2.md)。
- 后端 390 项通过，前端构建通过。使用隔离数据库和部署产物复测后台对照、草稿、保存、切换及丹恒开场。只重建本机 compose app，健康接口和后台页均为 200，容器确认 30 张 v2。临时 JWT 密钥会导致旧登录失效。
- 使用合成消息进行四角色 Qwen4 Max / Kimi K3.1 Pro 测试，调整后追加两角色首轮复测。有分析超时和测试进程收尾时后台 wiki 编译连接错误。仍需大样本盲评和长期记忆单独验证。工作区改动未提交。

### 2026-12-22 · Codex · 三模块验收和对话引擎集成

- 接手 TeleAgent A/B/C 交付，在原工作区审查接入，保留既有未提交修改。

### 2026-12-23 · Codex · 三模块集成收尾

- TeleAgent 交付依据为 docs/architecture 下 A 语义、B 记忆、C 人格三份报告。工作区接续到 main / 8d03eea，包含 d2d3a4f 的人格、语义和引擎相关内容。保留其他工作中的 README 改动。
- 接通普通聊天、SSE 和本地推演。加入角色专属偏好的同事务存储、查看与删除，排除共享话题和维基自动抽取。修复转述意愿、反讽、焦点变化、离线求助与单句代写。针对部分擅自承诺、添加材料和误读焦点的输出限制为最多重写一次，单独统计模型用量。详见 [第三版集成记录](docs/architecture/dialogue-engine-v3.md)。
- 后端 529 项通过，前端构建及浏览器隔离库验证通过。千问两角色合成实聊发现焦点和擅自承诺问题，已收紧规则，未做全角色独立盲评。部分隔离脚本关停时后台维基编译出现 ReadError。
- 已重建本机 Compose 的 app，健康接口和后台页面均为 200。容器检查 30 张卡、180 组示范、30 个角色推演、新偏好表及 yui / nuan 白名单。临时登录密钥可能导致旧会话需要重新登录。未推送代码。

### 2026-12-23 · Codex · 第四轮 TeleAgent 交付验收与轨迹更新

- 在 main / 8d03eea 原有工作区继续，未改他人的 README.md。A 精修六张卡，B 关系状态与原话识别接入会话，C 规则与盲评工具独立复核。详情及可复查数据见 [第四轮验收](docs/teleagent-round4/README.md)。
- 普通和 3D 聊天共用新版轨迹，新增语境与用户意愿、决策及关系原因、独立记忆与示范、写入结果、重写用量。保留历史轨迹。修正检索计时。后台推演显示关系阶段。
- 536 项后端回归通过，53 项 B 合同测试在接入版通过。六人八组三轮规则偏差 48/144 → 0/144。千问用同一句虚构消息做六角色抽查，仍有相似开头。盲评配对工具已验证，未进行真人打分。
- 重建本机 app，健康及后台 HTTP 200，容器确认 30 张卡与 180 组示范。临时登录密钥问题仍在。工作区未提交。

### 2026-12-24 · TeleAgent · 知识库管理页（当前会话）

- 开工基准 main / `642b653`，工作区已有第六轮文档等未提交改动，予以保留。范围：知识库管理端 CRUD 与后台页面；不改对话、角色卡、3D，不重建运行中容器。
- 新增/修改：`backend/app/routers/admin.py`（知识库管理节）、`frontend/src/views/admin/Knowledge.vue`（新增）、`frontend/src/router/index.js`、`frontend/src/views/admin/AdminLayout.vue`、`backend/tests/test_admin_knowledge.py`（新增）、`README.md`、`ARCHITECTURE.md`、本台账。
- 功能：`GET/POST/PUT/DELETE /api/admin/knowledge`（搜索/分类/分页 + 分类计数 + 摘要），单篇 GET 供编辑、不计阅读数；分类支持自定义；不改表结构、无迁移；用户端列表与聊天 RAG 实时读库，保存即生效；删除最后一篇时提示「清空后重启会重新导入内置文章」（seed_articles 仅在表空时执行）。
- 验证：py_compile 通过；`pytest tests/test_admin_knowledge.py` 2 项通过（CRUD、普通用户 403、400/422 校验、用户端联动、RAG 段落即时用新内容）；`npm run build` 通过；临时 SQLite + 8010 独立端口 Edge headless 冒烟 14/14 通过（菜单/列表/KPI/分类筛选/搜索/新增含预览/编辑回填与保存/删除/无控制台错误），截图与结果在 `.temp/kb_smoke/`。临时服务已停止、临时库已清理。按小改动轻量验证口径未跑全量回归。
- 已知缺口：运行中 Docker 容器仍是旧代码，需 `docker compose up -d --build` 后才能在线上看到新页（本次未重建，避免影响运行中服务）；种子实际 18 篇，README/ARCHITECTURE 原「17 篇」已顺手更正；管理操作审计日志仍缺失（既有缺口，未在本次处理）。
- 回退：撤销 admin.py 知识库节、删除 Knowledge.vue 与测试文件、还原路由/菜单/文档改动即可；无数据迁移，存量文章不受影响。
- 收尾 `git status --short`：会话期间出现并发第七轮改动（dialog_policy / dialogue_engine / response_focus / semantic_understanding/rules、ResponseFocus.vue、TraceDecision.vue、test_round7_context.py、docs/teleagent-round7/），均未触碰；本次只认领上述知识库相关文件与台账。

> AI生成
