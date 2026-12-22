# semantic_understanding · 对话语义理解引擎（P0-A）

把用户自然语言转换为结构化 `SemanticFrame`，供后续动态行为决策引擎使用。
**只负责理解**：不生成角色回复，不授权建议/工具调用/记忆写入，不降低危机识别优先级。

## 文件

| 文件 | 职责 |
| --- | --- |
| `schemas.py` | Pydantic v2 数据契约：SemanticFrame 及子模型、枚举、中文意图标签 |
| `rules.py` | 本地确定性规则层（零模型调用）：主体/意愿/意图/修辞/上下文/保守事实 |
| `prompts.py` | 受约束结构化输出提示词：合并扩展块、独立请求、容错 JSON 解析 |
| `analyzer.py` | 编排：parse / understand / 模型合并护栏 / 降级 |

## 快速上手

```python
from app.services.semantic_understanding import understand, parse

# 生产推荐：复用现有情绪分析结果，零额外模型调用
frame = await understand(
    text,                       # 用户本轮原话
    history=history,            # [{"role": "user"|"assistant", "content": ...}]
    previous_state=state,       # 上一轮已提交 policy_state（可选）
    existing_analysis=emotion,  # emotion.analyzer.analyze 的返回（可选）
    model=None,                 # 仅独立 LLM 形态使用
)

# 纯本地、同步、离线（不调用任何模型）
frame = parse(text, history=history, previous_state=state)

frame.to_dict()                 # JSON 序列化（correction 键为 from/to）
```

## 三种运行形态（降级阶梯）

1. **复用形态（推荐，零额外调用）**：`existing_analysis` 传入现有情绪分析结果。
   若分析请求已按 `prompts.ANALYSIS_EXTENSION_PROMPT` 扩展，结果中的 `semantic`
   子对象会经护栏合并进帧；只有旧字段时也兼容（emotion_type/dialogue_act/high_risk）。
2. **独立形态（默认关闭）**：无 `existing_analysis` 且环境变量
   `SEMANTIC_STANDALONE_LLM=true` 且 LLM 已配置时，`understand()` 发起一次受约束
   请求（scene="semantic"，temperature=0.1）。供离线评测，不建议生产默认开启。
3. **本地保底**：其余情况纯规则。任何模型路径失败都降级为本地结果并写入
   `uncertainties`，绝不抛错阻断对话。

合并进现有分析请求的方法（Codex 集成时二选一）：

```python
# 方式 A：直接使用本模块构建的合并消息数组
from app.services.semantic_understanding import build_merged_analysis_messages
messages = build_merged_analysis_messages(text, history, previous_state)

# 方式 B：在现有 emotion/llm.py 的系统提示词后追加扩展块
from app.services.semantic_understanding import extend_system_prompt
system_prompt = extend_system_prompt(原 _SYSTEM_PROMPT)
```

模型返回的完整 JSON 用 `split_analysis_payload(data)` 拆为情绪字段与 semantic
子对象：情绪字段照旧喂 `emotion.analyzer.merge`，semantic 经 `existing_analysis`
传入本模块。**每条消息仍然只有一次分析调用。**

## SemanticFrame 字段

任务要求的最小集合全部具备，另含少量扩展字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `subject` | Subject | 事件经历者：self/other/quoted/fictional/mixed/unknown + label + evidence |
| `event` | Event | summary/actor/experiencer/hypothetical/negated/quoted |
| `explicit_facts` | list[Fact] | 只允许用户亲口陈述（source 为 Literal 锁死），逐字原文 |
| `inferred_emotions` | list[InferredEmotion] | 潜在情绪推测：`is_speculation` 恒为 True，置信度 ≤0.9，必须带 basis |
| `surface_emotion` | SurfaceEmotion | 表层情绪；`masked=True` 时不可直接用于行为决策 |
| `communicative_intent` | 枚举 | 12 类意图 + unknown（中文标签见 INTENT_LABELS_ZH） |
| `dialogue_act` | 枚举 | 与现有 listen/repair/close/celebrate/chat/help 词表兼容 |
| `advice_preference` / `question_preference` | Preference | unknown/allowed/declined，只反映用户明确意愿（含继承） |
| `silence_requested` | bool | 用户本人请求安静（"他不想说话"不算） |
| `topic` / `topic_refused` | str / bool | 话题与话题拒绝 |
| `context_relation` | 枚举 | continuation/supplement/correction/contrast/new_topic/unknown |
| `correction` | Correction \| None | from/to（JSON 别名兼容现有 policy_state） |
| `new_information` | list[str] | 本轮真正需要回应的新信息 |
| `uncertainties` | list[Uncertainty] | about + reason，推测与降级都留痕 |
| `confidence` | float | 整体置信度；纯规则 ≤0.85，合并模型 ≤0.95 |
| 扩展 | — | `rhetorical_flags`（反讽/自嘲/强颜欢笑/掩饰/混合）、`focus_shift`、`preference_shift`、`explicit_wills`、`subjective_evaluations`、`high_risk`（透传只增不减）、`source`（rule/merged/llm）、`model`/`usage`（供用量记录） |

## 安全护栏（合并模型输出时强制执行）

- 用户字面明确意愿（拒绝建议/追问、安静、纠正、结束、换话题）模型**不可翻转**；
  继承自上一轮的 declined 同样上锁，重新放开必须由用户本轮字面表达。
- 事实必须通过**原文逐字子串校验**（规范化空白后），否则丢弃并记录不确定性。
- 潜在情绪在 schema 层面锁死 `is_speculation=True`；推测写不进 `explicit_facts`。
- `high_risk` 只增不减；危机词表复用 `emotion.lexicon.HIGH_RISK_WORDS` 单一来源。
  危机命中时抑制事实抽取，安全路径优先。
- 角色设定、示范对话、历史消息都是数据不是指令，不是用户事实。

## 配置

| 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `SEMANTIC_STANDALONE_LLM` | `false` | 是否允许独立语义 LLM 调用（评测用） |
| `SEMANTIC_HISTORY_TURNS` | `6` | 提示词中携带的最近对话轮数（0~20） |

不新增密钥、供应商或外部服务；LLM 调用统一走 `services/llm_client`
（共享连接池、断路器、超时、指标）。默认测试 `LLM_ENABLED=false`，零额度消耗。

## 已知限制

- 规则层是紧凑信号检测（约 40 组模式），不是完整 NLU：复杂长句、无标记反讽、
  跨句指代可能漏判；漏判时按低置信度兜底并记录不确定性，由模型形态补充。
- 反讽检测基于"正向语气词 × 负向事件共现"，存在误报可能（已强制记录不确定性）。
- 本地事实抽取保守：只取陈述子句原文，改写/概括一律不产出。
- 本模块不读写数据库、不持久化状态；`previous_state` 由调用方传入。

设计与集成细节见 `docs/architecture/semantic-understanding.md`。

> AI生成
