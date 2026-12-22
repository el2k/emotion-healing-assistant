# P0-A 交付报告 · 对话语义理解引擎

- 记录 ID：20261222-p0a-semantic-01
- 任务：P0-A 对话语义理解引擎（Codex 总体架构，本报告供其验收与集成）
- AI 产品／客户端：TeleAgent（当前会话）
- 底层模型与版本：未知（按台账口径不记录路由名）
- 归属证据等级：B（当前会话实际开发与验证）
- 日期：2026-12-22（本机时间）
- 基准分支与 commit：main / `8854d7f`（开工时工作区已有大量他人未提交改动，均未触碰）
- 状态：**开发完成，等待 Codex 验收。未提交 Git、未部署、未重启容器、未改数据库、未改真实配置。**

## 1. 新增文件（全部为新增，未修改任何现有文件）

| 文件 | 说明 |
| --- | --- |
| `backend/app/services/semantic_understanding/__init__.py` | 公开接口导出 |
| `backend/app/services/semantic_understanding/schemas.py` | SemanticFrame 及子模型（Pydantic v2）、枚举、校验规则 |
| `backend/app/services/semantic_understanding/rules.py` | 本地确定性规则层（零模型调用，离线可用） |
| `backend/app/services/semantic_understanding/prompts.py` | 受约束结构化输出提示词、合并扩展块、容错 JSON 解析 |
| `backend/app/services/semantic_understanding/analyzer.py` | 编排：parse/understand/模型合并护栏/降级 |
| `backend/app/services/semantic_understanding/README.md` | 模块接口说明与集成指引 |
| `backend/tests/test_semantic_understanding.py` | 43 项单元测试（LLM 全打桩，零额度） |
| `docs/architecture/semantic-understanding.md` | 设计文档（问题映射、架构、契约、安全边界、集成步骤） |
| `docs/architecture/teleagent-A-report.md` | 本报告 |

`git status --short` 核对：本次仅新增 `backend/app/services/semantic_understanding/`、
`backend/tests/test_semantic_understanding.py`、`docs/architecture/` 三处未跟踪条目；
`chat_service.py`、`dialog_policy.py`、`personas.py`、`config.py`、`llm_reply.py`
及其他现有文件零改动（开工前已存在的他人差异保持原样）。

## 2. 对外接口

```python
from app.services.semantic_understanding import understand, parse

# 统一异步入口（任务规定签名）
async def understand(
    text: str,
    history: list[dict] | None = None,
    previous_state: dict | None = None,
    existing_analysis: dict | None = None,
    model: str | None = None,
) -> SemanticFrame

# 同步、不调用模型的解析/降级接口
def parse(text, history=None, previous_state=None, existing_analysis=None) -> SemanticFrame
def from_existing_analysis(text, analysis, history=None, previous_state=None) -> SemanticFrame

# 模型输出合并（带安全护栏，可独立用于评测）
def merge_model_payload(frame, payload, original_text) -> SemanticFrame

# 合并进现有分析请求的提示词工具（零额外调用的关键）
ANALYSIS_EXTENSION_PROMPT                      # 追加到 emotion/llm.py 系统提示词
build_merged_analysis_messages(text, history, previous_state)
extend_system_prompt(base_prompt)
split_analysis_payload(data) -> (情绪字段, semantic|None)
```

`SemanticFrame` 具备任务要求的全部字段：subject / event / explicit_facts /
inferred_emotions / surface_emotion / communicative_intent / dialogue_act /
advice_preference / question_preference / silence_requested / topic /
context_relation / correction / new_information / uncertainties / confidence，
另含 rhetorical_flags、focus_shift、preference_shift、explicit_wills、
subjective_evaluations、high_risk（透传）、source/model/usage 等扩展字段。
`frame.to_dict()` 输出 JSON（correction 键为 from/to，兼容现有 policy_state 口径）。

## 3. 依赖

- Pydantic v2（本机 2.14.2，随 fastapi 已安装，**无需新增依赖**，requirements.txt 未动）。
- 复用现有模块：`app.emotion.rule_engine` / `app.emotion.lexicon`
  （HIGH_RISK_WORDS 单一来源）、`app.services.llm_client`（共享连接池/断路器/超时/指标）。
- 未创建新密钥、供应商或外部服务；未修改 config.py。模块自有开关走环境变量：
  `SEMANTIC_STANDALONE_LLM`（默认 false）、`SEMANTIC_HISTORY_TURNS`（默认 6）。

## 4. 验证结果（本次实际执行）

环境：`backend/.venv`（Python 3.12.13），conftest 强制 `LLM_ENABLED=false`、
临时 SQLite，LLM 路径全部打桩，**未消耗任何真实模型额度**。

| 验证 | 命令（backend 目录） | 结果 |
| --- | --- | --- |
| 模块语法编译 | `python -X utf8 -m py_compile app/services/semantic_understanding/*.py` | COMPILE_OK |
| 冒烟（8 验收案例+边界） | `python -X utf8 .temp/p0a_smoke.py`（仓库根，临时脚本） | 8 案例全部符合预期 |
| 新增单元测试 | `python -X utf8 -m pytest tests/test_semantic_understanding.py -q` | **43 passed** |
| 与决策层共存回归 | `python -X utf8 -m pytest tests/test_semantic_understanding.py tests/test_dialog_policy.py -q` | **308 passed** |
| 完整后端回归 | `python -X utf8 -m pytest -q --disable-warnings --tb=line` | **433 passed, 1 warning**，退出码 0 |

唯一 warning 为既有的 pytest-asyncio fixture loop scope 弃用提示，与本次改动无关。
433 = 既有 390 + 本次新增 43，无既有测试失败。

### 验收案例实测（本地规则层，无模型）

| 输入 | 关键结果 |
| --- | --- |
| 今天领导又骂我了，哈哈，真是太棒了。 | subject=self、actor=领导；sarcasm 标记；表层喜悦 masked=True；推测委屈0.6/愤怒0.45 且带不确定性；不判求助 |
| 我朋友最近失业了，我不知道怎么安慰他。 | subject=other/朋友；seek_advice；事实 subject_kind=other，不误归用户 |
| 你先别给我建议，我只想吐槽。 | advice=declined；intent=vent；act=listen |
| 刚才不想听建议，现在你可以帮我分析一下。 | advice=allowed（最后意愿优先）；preference_shift=True；relation=contrast |
| 不是主管，是和我同组的同事。 | correction from=主管 to=和我同组的同事；act=repair；"不是主管"不入事实 |
| 他不想说话，但是我想知道该怎么办。 | silence=False；subject=other；seek_advice、advice=allowed |
| 我只是想安静一会儿。 | silence=True；quiet_company；建议与追问同时 declined |
| 我最难受的是，开会的时候我就在旁边，没出声。 | relation=supplement；focus_shift=True；subject=self；新信息=在场沉默；继承 declined 不解除 |

另覆盖：引述求助不算请求、双重否定、同句改口、否定安静、他人晚安不算结束、
换话题清除旧限制、状态继承、否定事件标记、虚构不入事实、混合情绪、强颜欢笑、
危机透传只增不减+事实抑制、模型护栏（意愿锁/事实逐字校验/非法枚举回落/推测约束）、
独立 LLM 成功/失败/异常三态、空与坏输入不崩溃、序列化往返。

## 5. 安全与计费影响

- 危机识别优先级不降低：high_risk 只增不减，词表复用单一来源；危机路由仍在
  chat_service/dialog_policy 既有固定路径，本模块不介入。危机回归包含在 433 项内通过。
- 不授权建议/工具/记忆写入；不生成回复；不读写数据库；无持久化副作用。
- 计费链路零接触：未改 llm_usage/points/事务。合并形态不新增调用；独立形态
  （默认关闭）的用量经 frame.model/usage 透出，供集成方按现有口径记录。

## 6. 已知限制

1. 规则层为数十组紧凑模式，非完整 NLU：无标记反讽、跨句指代、复杂长句可能漏判，
   按低置信度兜底并留痕，需合并形态的模型理解补充。
2. 反讽=正向语气×负向事件共现，存在误报可能（已强制记录不确定性）。
3. 事实逐字校验是刻意保守取舍：模型改写/概括型事实会被丢弃。
4. 纠正主体判定依赖"是X"片段主语信号，罕见句式可能误判。
5. **未做真实模型联调与盲评**（任务要求默认测试零额度）；semantic 扩展提示词
   在真实千问/Kimi 上的输出质量、以及语义帧对自然度的收益，需 Codex 集成后
   按 role-cards-v2 验收单实测。
6. 未接入运行链路（文件范围约束），生产行为暂无变化。

## 7. Codex 集成方法（摘要）

详细步骤见 [设计文档 §5](semantic-understanding.md)。最小接入：

1. `emotion/llm.py`：系统提示词追加 `ANALYSIS_EXTENSION_PROMPT`；返回 dict
   追加 `"semantic": data.get("semantic")`。
2. `emotion/analyzer.py::merge`：透传 semantic 键（现有 merge 不复制未知键）。
3. `chat_service.run_pipeline`：情绪分析后调用
   `frame = await understand(content, history=history, previous_state=previous,
   existing_analysis=emotion, model=model)`，将 frame 交给后继行为决策引擎；
   过渡期可把 frame 的意愿/纠正字段映射进 dialog_policy 输入。
4. 每条消息仍只有一次分析调用；独立形态开关默认关闭。
5. 建议白名单灰度（yui/nuan 先行），危机与计费既有回归必须保持通过。

## 8. 回退方法

模块纯新增、无迁移、无配置变更、无运行链路引用。回退只需删除第 1 节所列
新增文件（或忽略不调用），现有行为完全不受影响。不要整仓检出——工作区仍有
其他 AI 的并发改动。

## 9. 遗留与下一步

- 等待 Codex 验收与统一集成；台账登记由 Codex 统一处理（本报告即 B 级记录素材）。
- 集成后建议：真实模型 semantic 输出质量抽检、20 组盲评（role-cards-v2 口径）、
  语义帧落库字段（Message.detail.semantic_frame）与链路追踪节点命名由 Codex 定夺。
- 临时冒烟脚本 `.temp/p0a_smoke.py` 不属于交付物，已清理；模块内 `__pycache__` 已清理（*.pyc 本就被 .gitignore 忽略）。
- 收尾时工作区出现其他 AI 新增的并发目录（memory_engine、personality_engine、personas_v3_drafts 等），均未触碰。

> AI生成
