# AI 接手入口

**角色管理已定版。** 先读[全角色定版说明](docs/role-release.md)。第十一轮试验已结束，三组任务书和实测脚本留作归档。

**知识库已定版，本机 Docker 已更新。** 18 篇长文和 12 张场景卡已启用。发布、停用自动更新 backend/seed/knowledge-published.json，启动时增量同步。先看[跨环境同步](docs/knowledge-sync.md)、[审核记录](docs/knowledge-scenes.md)和[定版与反馈](docs/knowledge-release.md)。用户授权 Codex 负责内容审核。

先按用户交给你的任务选下方一段，进入对应文档。多项工作一起交给你时，分开验证、分开汇报。命令默认从仓库根目录的 PowerShell 执行。

| 任务 | 先读 | 当前状态 |
| --- | --- | --- |
| A 继续精修晴夏，或制作新 3D 形象 | [建模、导出、接入和验收](docs/avatars/README.md) | 初遇、晴夏均已可选。晴夏是可交互的阶段版本，与设定图仍有差距 |
| B 维护角色对话 | [定版说明](docs/role-release.md) · [第三版架构](docs/architecture/dialogue-engine-v3.md) | 30 个内置角色已统一接入。保留第十轮表达、采用纠错修补，额外推断检查关闭。已在本机验收，未部署。 |
| C 重构角色广场 UI | [多 AI 开发记录](AI_WORKLOG.md) · `frontend/src/views/Personas.vue` | 本次按精细原画图鉴方向重构；不改变聊天创建、3D 跳转和角色数据 |
| D 优化知识库 | [内容管理](docs/knowledge-admin.md) · [对话反馈](docs/knowledge-release.md) | 本机 30 条资料已启用，下一步按真实反馈确定选题。 |

本机项目根目录为 `C:\Users\hmx\Desktop\emotion-healing-assistant`。先运行 `git status --short`，区分已有改动与本次工作。若只收到一份文档且不能访问仓库，需要先取得项目文件。换电脑时参考建模文档恢复便携版，本机绝对路径不会跟随仓库迁移。

## 多 AI 协作台账

所有 AI 开工前阅读 [AI_WORKLOG.md](AI_WORKLOG.md)，登记基准提交、任务范围和他人未提交改动；收尾时追加实际修改文件、验证命令与结果、遗留问题和回退方式。只能确认成果而无法确认身份时写「AI 归属未确认」，不要根据提交作者、运行时模型或代码风格猜测。认领文件前重新读取最新磁盘内容，避免覆盖其他 AI 的并发修改。

## 复制给负责 3D 的 AI

> 在 emotion-healing-assistant 仓库读取 AI_HANDOFF.md 和 docs/avatars/README.md。先运行只读检查，再并排查看 summer-concept.png、summer-vrm.png、summer-stage.png。沿用现有 Three.js 和 VRM 互动链路，优先解决近景面部、头发和侧面领口的差距。先用同一机位验证一项改动，再完成其余精修和接入。交付可编辑源文件、候选 VRM、实机三视图、页面截图、动作与切换测试、许可和回退方法。现有生成器可复现基线，不能导出手工修改后的 .blend。若需要外部模型，先检查可修改和随网页再分发的授权。明确哪些效果与设计图仍有差距。

## 复制给负责对话的 AI

> 在 emotion-healing-assistant 仓库阅读 docs/role-release.md。角色方案已经定版。按具体缺陷维护并复跑全角色离线检查，保持事实、安全、用户意愿、计费和记忆边界。历史试验已结束。

## 两项工作如何衔接

- `persona_id` 决定聊天人格。初遇、晴夏都是 `yui`，换模型不换会话，也不重置对话状态。
- A 负责模型、材质、动作能力和切换。B 负责是否给建议、是否展示卡片、如何接话。两边都要动 `frontend/src/views/VrmChat.vue` 时先核对最新文件，分别修改相应区域。
- 建议 B 通过可选 `flow.behavior` 通知前端，旧数据缺字段时继续用现有情绪映射。`action` 已用于工具卡。具体字段以对话实施单为准。
- 每次交接附上已改文件、复现命令、实际结果、剩余缺口及下一步。涉及尚未提交的工程、模型和文档，交接给外部 AI 时要一并提供。

> AI生成
