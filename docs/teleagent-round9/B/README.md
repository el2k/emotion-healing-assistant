# B 组 · 六角色表达同质化离线分析

只写 `docs/teleagent-round9/B/`。标准库实现，不导入业务应用，不调用模型/网络/服务/数据库。
历史输入仅只读处理 `docs/teleagent-round8/C/runs/eval08/private/r7.jsonl` 与 `r8.jsonl`（采样冻结记录，各 72 行）。
`private/` 与 `__pycache__/` 已由 `B/.gitignore` 忽略（`git check-ignore` 已确认）；真实片段、题号、逐条定位只落在 `B/private/`，公开文件仅含汇总。

## 两条实际执行命令（仓库根目录运行）

```bat
backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round9\B\check.py

backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round9\B\analyze.py --old docs\teleagent-round8\C\runs\eval08\private\r7.jsonl --new docs\teleagent-round8\C\runs\eval08\private\r8.jsonl --out docs\teleagent-round9\B
```

可选私有诊断（配置字面重叠对照，输出仍只写 private/）：

```bat
backend\.venv\Scripts\python.exe -X utf8 -B docs\teleagent-round9\B\private\diagnose.py
```

缺少历史文件时：`analyze.py` 明确拒绝（退出码 2）；`check.py` 的合成验证仍可独立运行，结果如实写明。

## 文件

| 文件 | 内容 |
| --- | --- |
| `analyze.py` | 对齐校验 + 量化分析；产出 `aggregate.json`（公开汇总）与 `private/detail.jsonl`（逐条定位） |
| `check.py` | 原创合成数据自测，34 项；含异常拒绝与方法局限报告 |
| `aggregate.json` | 两版全部汇总数字（无原文、无题号） |
| `findings.md` | 公开诊断：三个优先问题、证据、可能来源、改进点、误杀风险（虚构示例） |
| `private/diagnose.py` | 私有诊断脚本：片段×配置字面重叠、开头簇、标志词、模板明细 |
| `private/diagnosis.md` / `diagnosis.json` | 真实片段与逐条定位（仅本地人工核查，勿提交/外传） |
| `private/detail.jsonl` | analyze 产出的逐条明细 |
| `private/probe_schema.py` | 数据结构探查（只输出字段名/计数） |
| `private/check_data/` | check.py 生成的合成数据与 CLI 输出 |

## 统计口径（可复算）

**归一**：NFKC → 省略号还原（`...`→`…`，先于标点映射，避免省略号被拆碎）→ 标点映射（`,.! ?;:~` 及引号 `「」『』‘’` 统一为中文标点/`“”`）→ 去全部空白 → `。。`→`。`。

**阈值**：共享片段≥6 归一字符且≥4 有意义字符（汉字/字母/数字）；开头/收尾≥3 有意义字符（容纳三字接话）；双方均≤12 有意义字符＝正常短答对，单列；用户原话覆盖率≥0.5＝重复述倾向，单列。

**分母**：每版 12 个同题轮组 × C(6,2)=15 → 180 对跨角色比较；跨轮复用 6 人 × 4 题 × C(3,2)=3 → 72 对。重点角色对（小窝×姐姐、小窝×雏田、妈妈×姐姐）各 12 对。

**重叠去重**：`difflib.SequenceMatcher(autojunk=False)` 匹配块天然非重叠、单调；同对同串去重后计 distinct；句首 (0,0) 块归开头指标，不重复计入内部片段。

**碎片分类（互斥，优先级）**：`user_echo`＝用户原话（该题任一轮）子串（共同事实/复述）→ `quoted`＝引号内 → `boilerplate`＝配置兜底整句子串或角色口头禅 → `internal_other`＝其余内部共享片段（同质化信号）。`pairs_with_any_shared` 含 user_echo，`pairs_with_internal_other` 已剔除用户原话/引用/套话，两者并列报告。

**开头/收尾**：首句/末句（按 `。！？…；` 切分）与首分句/末分句（按 `，。！？…；` 切分）分别判等。

**可比子集**：双方 `degraded` 明确为 False、`reply_source` 与 `source_detail.source` 均为 llm、回复非空。任一字段缺失→不可比（区别于 False），单独计数。

**对齐校验**：键 (persona_id, case_id, turn) 唯一；6 角色 × 4 题 × 3 轮完整；同组六人 user_text 一致；两版同组 user_text 一致。重复键/缺行/错位/异常轮次→明确拒绝（退出码 2），绝不静默去重。错误信息只含行号/角色/轮次，不含题号与会话标识。

**plan 对照**：行为/接话方式/回应重点场景的组内一致性与重复信号共现；旧版缺 `delivery`、`voice` 标为不可比。共现≠因果。

## 结果摘要（详见 aggregate.json / findings.md）

- 模板兜底：旧 2/72（2.78%）→新 5/72（6.94%），拦截原因全部为建议限制，全部发生在首轮闲聊；7 条兜底均为角色 voice 库随机抽取（小库 2–4 句，按极性而非行为选库）。
- 相同首句：旧 4/180→新 8/180；新版 6 对来自同一更正轮（4 角色同一开头）。相同首分句：旧 15→新 30。收尾相同：两版均 0。
- 内部共享片段对（剔除用户原话/引用/套话）：旧 43/180（23.89%）→新 28/180（15.56%）；可比子集 25.29%→17.61%。集中在第 2–3 轮、同接话方式。
- 让步式"…是真的"：旧 3 条→新 6 条，从 2 角色扩散到 4 角色。
- 跨轮整句重复 0、固定开场白 0、口头禅命中 0、标志词跨角色泄漏 0：会话内去重与词汇区分有效；趋同在句式/语用框架层。
- 50 个去重内部片段仅 4 个与生产配置≥4 字字面重叠：多数为共享约束下的自发趋同。
- 自测：check.py 34/34 通过（标点差异、仅复述用户词、同义不同词、配置套话、短句、模板、错位/缺行/重复键、缺字段与否、CLI 端到端）。

## 限制

- 历史采样记录≠当前修补版表现；每条件一次生成、4 题复用，分母小，单组簇不推断整体。
- 字面法无法识别同义改写；语义一致不等于表达同质化，不据此推断角色好坏。
- 短答/覆盖率阈值为经验口径，边界样本需人工核查（private 明细）。
- plan 共现只是相关；配置字面重叠只是可能来源线索，非因果证明。
- 不接入线上拦截，不修改任何生产文件。代码来源对照指向当前工作区磁盘状态（含其他会话未提交改动）；采样记录早于修补，来源归因为待验证假设。

> AI生成
