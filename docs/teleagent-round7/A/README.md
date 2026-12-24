# A · 六个人如何接同一句闲聊（第七轮）

角色认知层设计与对照示例。只写本目录，未改任何生产代码、角色卡或信号词。
所有片段与接话均为**创作示例**；`check.py` 的输出是**开发回放**，不是真实模型输出，也不是真人评测。

## 文件清单

| 文件 | 作用 |
|------|------|
| `everyday.json` | 六角色 everyday 替换配置候选，根键恰好 nuan/yui/mama/sister/hinata/zhongli，每值含 focus/stance/requires/fallback |
| `contrasts.md` | 四个原创日常片段 × 六角色接话（24 句）＋关注点/越界分析＋删称呼差异检查；内嵌机器可读 JSON 数据块 |
| `check.py` | 离线结构与门槛校验：静态提取生产 `_SIGNALS`，回放主/备角度，扫描 24 句越界 |
| `validation-result.json` | `check.py` 实跑结果（PASS） |
| `README.md` | 本文件 |

## 复现命令（仓库根目录）

```
backend\.venv\Scripts\python.exe -X utf8 -B docs/teleagent-round7/A/check.py
```

退出码 0 = PASS，1 = FAIL。结果同时写入 `validation-result.json`。
脚本只用标准库，不 import 生产模块（避免副作用），不联网，不调用模型。

## 实际结果

最近一次实跑：**PASS**，退出码 0，零错误。

四片段信号回放（与生产 `_SIGNALS` 同口径）：

| 片段 | 类型 | 触发信号 | 主角度角色 | 备用角度角色 |
|------|------|----------|------------|--------------|
| F1 | 无明显情绪 | choice | sister, zhongli | nuan, yui, mama, hinata |
| F2 | 轻微顾虑 | effort | mama | nuan, yui, sister, hinata, zhongli |
| F3 | 明确选择 | choice, expression | nuan, sister, hinata, zhongli | yui, mama |
| F4 | 意外细节 | detail | yui | nuan, mama, sister, hinata, zhongli |

- 六角色各自在 ≥1 个片段走主角度；四个门槛 expression/detail/effort/choice 均被触发。
- F1 同时演示了「多数角色走 fallback 仍可辨认」：fallback 文本各自保留认知签名。
- 24 句接话通过越界扫描：无姓名/称呼/口头禅、无追问/反问、无建议/指令、无编造共同经历、
  无讲课/升华、无替用户决定、无替旁人下心理结论、无暗示现实到场。
- `everyday.json` 三文本字段长度 12–25 字，均 ≤60；requires 全部命中 `_SIGNALS` 键。

## 设计依据与关键决策

1. **人格来源**：`backend/prompts/personas.md` 六张现行卡的 personality/speech/cares/boundary。
2. **认知规则来源**：`backend/app/services/response_focus.json` everyday 段＋`response_focus.py` 的 `_SIGNALS` 与场景路由。
3. **小窝门槛改动**：原 `requires=self_judgment` 在 everyday **不可达**——`plan()` 里
   `distress/self_judgment` 会先把场景截到 `setback`。本轮改为 `expression`，使主角度在用户
   亲口给出评价/偏好时真正触发；fallback 仍保留「留意特意提到的小事」签名。
4. **门槛共用**：nuan/hinata 共用 expression，sister/zhongli 共用 choice（与生产现状一致）。
   差异落在 stance 与接话习惯：nuan 接住评价词并停住，hinata 轻声尊重偏好本身；
   sister 干脆肯定主动权，zhongli 舒缓辨一层取舍。
5. **三类高风险模式专项规避**：钟离讲课感（无古训/道理/升华）、妈妈替决定（无你应该/记得/张罗）、
   柚子编经历（无我也养过/我上次/我去过）。详见 `contrasts.md` 专项核对节。
6. **权限不变**：24 句全部停留 chat/listen 语域，不含建议、追问、反问，未改任何权限。

## 失败样例（校验会怎样报错）

`check.py` 在以下情况判 FAIL 并逐条列出：

- `everyday.json` 根键不是恰好六人，或某值字段不是恰好 focus/stance/requires/fallback。
- `requires` 不在生产 `_SIGNALS` 键中。
- focus/stance/fallback 非字符串或长度不在 1–60。
- 配置或接话含姓名/称呼/口头禅（如「妈」「姐」「柚子」「我在呢」「嗯……」「世间」）。
- 接话含追问/反问（？/难道/要不要）、建议/指令（你应该/记得/快去/不妨）、
  编造共同经历（我也养过/我上次/我去过）、讲课/升华（道理/古训/由此可见）、
  替用户决定（听妈/妈帮你/下一步你）、替旁人下心理结论（邻居肯定觉得）、暗示现实到场（我刚才看到）。
- 片段数 ≠4、类型未覆盖四类、接话总数 ≠24、某角色四片段从未走主角度、某门槛未被触发。

本轮实跑无上述任何失败。

## 局限

- **正则回放，非语义理解**：`check.py` 用生产 `_SIGNALS` 正则判断触发，不做深层语义；
  信号词命中与否不等于真实模型会否选中该角度。
- **场景路由为简化回放**：假设 everyday 开关开启、behavior 为 chat/listen、无历史、无更正/心愿/庆祝截流；
  真实 `plan()` 还受 frame、action、history 影响，本脚本不复刻全部分支。
- **越界扫描是保守启发式**：基于词表，可能漏掉不含标记词的隐性越界（如语气上的说教），
  也可能对个别合法表达误报；需人工复核，不能替代真人盲评。
- **创作示例非实测**：24 句接话是编辑判断下的创作，未喂给任何模型生成，也未做真人辨识测试。
  「删称呼后仍可辨认」是设计意图与人工核对结论，不是实测辨识率。
- **门槛共用带来的趋同风险**：nuan/hinata、sister/zhongli 同门槛，若模型只读 focus 不读 stance，
  仍可能趋同；集成后建议用隐藏角色名的同题采样做实测复核。

## 集成提示（供主工程，不在本目录执行）

`everyday.json` 每个值可直接替换 `response_focus.json` 中对应角色的 `everyday` 对象。
生产 `_profiles()` 校验字段 ≤80 字，本配置 ≤60 字，兼容。替换后应跑生产自检与同题采样复核，
本目录不提供、也不声称已完成线上验证。

> AI生成
