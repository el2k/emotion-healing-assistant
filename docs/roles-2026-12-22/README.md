# 角色卡试点与模型池 · 2026-12-22

> 本文保留两角色试点时期的方案和记录。全量发布后的字段、范围、测试与回退请看[角色卡第二版](../role-cards-v2.md)。

本机服务使用千问平台兼容端点。控制台筛选出 68 个仍有免费额度的条目，按用途筛选并实际验证以下 5 个通用文本模型。图像、语音等额度未转入聊天池。[决策模型](https://help.aliyun.com/zh/model-studio/decision-model-api)提供专用结构化判定，本次未用它替代聊天模型。

| 模型 ID | 控制台显示的额度到期日 | 接口处理 |
| --- | --- | --- |
| qwen4-max | 2027-02-14 | 默认，关闭思考 |
| qwen4-35b-a3b | 2027-03-05 | 关闭思考 |
| kimi-k3.1-pro | 2027-02-02 | 省略 temperature 和思考开关 |
| deepseek-v4.1-flash-1214 | 2027-03-16 | 关闭思考 |
| glm-5.4 | 2027-03-05 | 使用平台默认思考和采样参数 |

每个模型的免费额度总量为 100 万 token。到期日来自当日控制台，未确认旧模型下线。应用用量取自自身日志，其他应用和本次直接探测消耗不会自动回填。额度和日期会变化，按[阿里云额度说明](https://help.aliyun.com/zh/model-studio/new-free-quota)与账户页面复核。未修改云端开关，本地不会在到期时自动停用模型。

## 运行与回退

- [模型设置](../../backend/seed/llm_models.json)保留 20 个停用模型，新增 4 个并保留 Kimi。旧偏好在请求时回退到可用默认模型，账户、历史用量与偏好记录保留。沿用本机原密钥，更新了忽略跟踪的 backend/.env 中 LLM_MODEL。参数适配限定在原有 dashscope.aliyuncs.com 主机。
- 已预览并执行 [apply_model_pool.py](../../backend/apply_model_pool.py)，再预览无差异。日常启动只补缺失模型。显式导入会覆盖快照内模型的管理设置，执行前保存模型设置。快照外的模型仍保留。导入前本机表快照位于 `.temp/before-model-import.json`，原 21 项种子在 `.temp/old-model-pool-20261222.json`。临时目录清理后需从版本历史和管理备份恢复。
- 如需回到导入前的表设置，可在本机根目录先执行 `docker cp .temp/before-model-import.json emotion-healing-assistant:/tmp/pool-before.json`，再执行 `docker compose exec app python apply_model_pool.py --snapshot /tmp/pool-before.json` 预览，确认差异后加 `--apply`。导入前的表已在旧服务启动时自动补入新 ID。同步检查种子与本机默认模型，避免启用无免费额度的旧模型。旧镜像本机标签为 `emotion-healing-assistant:before-cards-20261222`。
- 只回退角色卡可设 `ROLE_CARDS_ENABLED=false` 并重建 app 容器，基础行为、记忆、示范和模型池仍独立配置。启动日志提示未能持久化临时 JWT 密钥，重启后可能需要重新登录。未改登录配置。

## 角色如何决定下一句

角色已有的 Markdown 人设仍负责背景和语气。新增的 [JSON 卡](../../backend/app/services/role_cards/)控制各自的倾听顺序、冷却轮数、口头禅与分场景备用回复。只试点 yui、nuan。高风险和纯图片继续使用原专用分支。模型不能直接授予自己建议、工具或记忆写入权限。

1. 在原有情绪分析中增加限定取值的说话目的，处理反讽、误解、倾诉和告别。显式拒绝、纠正、换话题和前文状态由[决策代码](../../backend/app/services/dialog_policy.py)处理。没有新增一次模型请求。
2. [角色卡运行时](../../backend/app/services/role_card.py)读取当前会话上一次已提交状态。柚子先表达立场再回应细节，小窝先回应感受再留白。明确要求安静时使用一句简短确认。每轮最多选一组相关示范，不连续注入同一组。限制场景会在输出前检查重复，再根据需要去掉独立的惯用开头或降级到卡内语料。有效内容、具体求助和回忆沿用各自路径。
3. 参照 [Rasa CALM](https://rasa.com/docs/learn/concepts/calm) 分离行为决策和措辞，借鉴 [SillyTavern 的冷却机制](https://docs.sillytavern.app/usage/core-concepts/worldinfo/)及 [Generative Agents 的记忆检索](https://arxiv.org/abs/2304.03442)。当前事件记忆仍限少数主题。参考 [CharacterEval](https://aclanthology.org/2024.acl-long.638/) 单独评估角色一致性和自然度。本轮未微调模型，未使用真实用户聊天资料做训练。

## 实测和剩余问题

- 后端 pytest 384 项通过，1 条警告。Docker 前端构建通过，保留大文件警告。5 个模型在原密钥下均跑通普通和 SSE 接口。隔离数据库多轮联调最后一批 10 轮，9 轮直接输出大模型回复，1 轮 Qwen4 Max 走模板降级，未记录足够证据归因。此前 35B 把负面事件的后续细节判成庆祝，修正后复测为继续倾听。
- 运行 `backend\.venv\Scripts\python.exe -X utf8 tools/role_eval/replay.py .temp/new-role-eval`，输出目录需为新路径。离线 SQLite，20 组中文三轮输入 × 两角色 × 开关两种状态。每种状态 120 条回复、80 对相邻回复。关闭时 40 对相邻回复逐字相同，开启后 0 对。独立回复文本数从 12 到 34。比较仅针对本次降级回放，不能据此推断真人偏好或真实模型的复读率。
- 当前本机 `.temp/role-compare-final/review.json` 为 40 组匿名对照，转换表单独保存为同目录的 `private-key.json`，尚无人工投票。只给评审看 review.json。按[评测说明](../../tools/role_eval/README.md)解盲，统计中的 baseline 和 cards 表示版本。开发过程中已看过并修正部分失败场景，这批用例以后作为回归集。正式盲测要另取新题，观察事实准确性、是否尊重用户边界、自然度及去掉名字后的角色辨识率。
- [晴夏 2.1 资产验证和回退说明](../avatars/README.md)单独维护。
