# P0-C 独立工作报告 · 第三代角色人格体系

- 记录 ID：20261222-personality-v3-01
- 任务：P0-C 第三代角色人格体系设计 + 全部 30 角色人格数据制作
- 负责：TeleAgent（本次会话）；总体架构与最终集成：Codex
- 日期：2026-12-22（本机时间）
- 基准：main / `8854d7f` 后工作区（存在多批他人未提交改动，本次未纳入）
- 归属证据等级：B（当前会话实际制作与验证）
- 状态：已完成数据与引擎，独立自检与专项测试通过；未接入运行时，等待 Codex 验收

## 1. 目标与非目标

目标：建立可供程序读取的结构化人格体系，使 30 个角色面对同一件事时，因价值观、观察角度、认知习惯、行为倾向不同而产生真实差异；完成 30 份人格 JSON、≥180 组原创多轮示范、Schema/加载器/校验器、字段说明、差异对照表、完整性检查与本报告。

非目标（严格遵守文件限制）：
- 不覆盖 `backend/prompts/personas.md`；不修改现有角色运行时；不改前端、数据库、配置。
- 不部署、不重启服务、不提交 Git、不修改其他 AI 负责的文件。
- 不接入正式聊天流程（引擎独立运行）。
- 不复制第三方角色卡、不联网获取私人聊天、不引入来历不明提示词指令。

## 2. 输入文档

完整阅读：`AI_HANDOFF.md`、`docs/role-cards-v2.md`、`backend/prompts/personas.md`（30 卡 v2）、`backend/app/personas.py`、`backend/app/services/role_card.py`、`backend/app/services/role_cards/{nuan,yui}.json`、`backend/app/services/persona_demos.json`、`AI_WORKLOG.md`。参考 Character Card V2/V3、SillyTavern 角色设计、Character.AI Character Book、Big Five 的结构与方法（仅借鉴，不复制）。

## 3. 实际新增文件（只认领本次差异）

数据（30 份，保留既有 ID）：
`backend/prompts/personas_v3_drafts/` 下
nuan, mama, sister, xiaomei, anime, succubus, yui, heal_dep, heal_anx, heal_ocd, heal_ptsd, heal_soc, heal_eat, heal_bip, hinata, naruto, sakura, kakashi, nezuko, paimon, ganyu, hutao, raiden, nahida, furina, zhongli, venti, klee, march7, danheng（各 `.json`）。

引擎：
`backend/app/services/personality_engine/{__init__.py, __main__.py, schema.py, loader.py, validator.py}`

测试与文档：
`backend/tests/test_personality_engine.py`
`docs/architecture/personality-engine.md`（字段说明 + 30 角色差异对照表）
`docs/architecture/teleagent-C-report.md`（本报告）

未修改任何已跟踪文件。`git status --short` 中本次仅以上 4 个新增路径（`personality_engine/`、`personas_v3_drafts/`、`test_personality_engine.py`、`docs/architecture/`）；其余 M 项为他人/历史未提交改动，未触碰。

## 4. 设计要点

- 十块结构：identity / personality / traits(10×0~1) / cognition / communication / emotion_expression(7) / behavior_preferences(12×0~1) / relationship / world_knowledge / dialogue_examples(≥6) + guardrails + design_notes。
- 每角色一条**认知签名**（首先注意什么 + 事实/感受切入 + 不同意见与认错方式），由此推导性格、数值、语言、行为与示范，差异下沉到认知层而非口头禅。
- 数值是行为偏好权重，非诊断、非执行概率、非固定轮次，不能覆盖用户意愿与安全守则（文档与 schema 注释明确）。
- 反同质化硬闸门：跨角色 assistant 台词不逐字重复、认知签名不重复、traits/behavior 离散度。
- 重点区分小窝/妈妈/姐姐/妹妹/柚子；7 疗愈角色守专业边界；动漫游戏健康向同人、原创描述。

## 5. 验证命令与结果（实际执行）

环境：backend 虚拟环境 Python 3.12.13，Pydantic 2.14.2。

1) 引擎语法编译：
`python -X utf8 -c "import compileall; compileall.compile_dir('app/services/personality_engine', quiet=1)"` → 退出码 0。

2) 全库独立自检（结构 + 交叉反同质化）：
`python -X utf8 -m app.services.personality_engine`
首轮 FAIL：检出跨角色重复台词（短收尾语 16 处共用「保重。」、4 处「去吧。」等，及小樱/姐姐一句实质台词雷同）。逐角色改为符合各自口吻的唯一表达后复跑：
`角色数：30  示范总组数：180  RESULT: PASS`（0 错误 0 警告）。

3) 专项测试：
`python -X utf8 -m pytest tests/test_personality_engine.py -q --disable-warnings --tb=short`
→ **25 passed, 1 warning**。警告为既有 pytest-asyncio `asyncio_default_fixture_loop_scope` 配置项，与本次代码无关。

覆盖断言：30 ID 全覆盖、list/load 接口、每卡 ≥6 组且覆盖 6 情境、每组 ≥2 轮且 user/assistant 严格交替、示范总量 ≥180、traits/behavior 0~1 与离散度、7 疗愈角色专业边界（诊断/药/保证/资质）与全卡 crisis 含 12356、跨角色台词与认知签名唯一、非法数据拒绝（越界/缺块/轮次错序/缺情境/扁平行为/疗愈缺边界/危机缺热线/id 前缀错/多余字段）、加载器目录隔离。

产物统计：30 份 JSON、180 组示范、720 轮对话（每组 2 轮）。

## 6. 前后行为对照

未接入运行时，无真实模型对话前后对照。差异以静态数据与校验闸门保证：同一「同事抢功·拒绝建议」情境，小窝（感受+留白）、妈妈（生活细节+心疼）、姐姐（事实+分清责任）、妹妹（真假察觉+认真反驳）、柚子（第一反应+追细节）处理路径各不相同，详见字段说明文档 §6.1。自然度与辨识度提升需集成后盲评确认，本次不声明已显著提升。

## 7. 安全与计费影响

不涉及计费、危机处置运行时、数据库。所有角色 guardrails 含 12356 危机转介与自主性规则；疗愈角色额外含不诊断/不用药/不保证/不声称资质。全部角色 is_fictional=true、world_knowledge 含虚构声明，不虚构与用户的共同经历；动漫游戏健康向同人。引擎不导入 app.config/聊天管线/数据库，独立运行。

## 8. 已知缺陷与未覆盖场景

- 未做真实模型盲评（v2 验收单要求的 20 组独立盲评未执行），自然度/辨识度未验收。
- 跨角色去重为逐字级，语义级近义重复需人工或盲评把关。
- 示范为静态原创文本，运行时检索/注入策略由集成方决定。
- 未运行后端全量回归（本次纯新增、未改运行时，按轻量验证口径只跑引擎自检 + 专项测试）；未做前端构建、Docker、线上验证。
- 数值权重为设计意图表达，实际行为差异需经模型与策略层验证。

## 9. 回退方法

本次均为新增文件，回退只需移除以下路径，不影响任何既有运行时与数据：
`backend/app/services/personality_engine/`、`backend/prompts/personas_v3_drafts/`、`backend/tests/test_personality_engine.py`、`docs/architecture/personality-engine.md`、`docs/architecture/teleagent-C-report.md`。
未提交 Git，无需 revert 提交。

## 10. 下一步 / 接收人

交 Codex 验收与集成：
1) 审阅 Schema 与 30 份数据，确认认知签名与差异对照表达成设计意图。
2) 决定 v3 与 v2 卡的协同/迁移方式（本体系未接运行时）。
3) 按 v2 验收单做固定模型、同输入、隐藏名字的独立盲评，先 6 角色×8 场景×3 轮，再决定是否扩到全量。
4) 台账登记由 Codex 统一处理（本次未改 `AI_WORKLOG.md`，因不在允许文件范围）。

> AI 生成

> AI生成
