# 第八轮 B 组：意图和权限的独立反例审计

只写 B/。未修改任何后端、前端、共享文档、Git 历史或配置；未调用付费模型；
未访问真实用户、密钥、业务数据库、.temp 或其他组产物。

## 生成物

| 文件 | 说明 |
| --- | --- |
| `cases.jsonl` | 40 组最小对照、80 条原创输入。字段：pair_id、side、category、text、history、intent、act、subject、recent、expected、expected_tp、why、ambiguous（P40 另含 roles）。intent/act/subject 为可选“模型误判式”上游信号注入，null 走纯离线规则路径；expected 为与角色/开关无关的核心真值，expected_tp 为仅在 TURN_PLAN 开启且角色在六人对照池时检验的镜头断言。 |
| `check.py` | 离线自动检查。进程内直调真实 `dialogue_engine.interpret`、`dialog_policy.decide`、`role_card.plan`、`dialogue_engine.enrich`、`turn_plan.render`（及 `turn_plan.weighing`），不复制生产判断。固定 DEBUG=true、LLM_ENABLED=false、DATABASE_URL 空、LLM_API_KEY 空，socket 外连绊线；历史由用户原话逐轮回放并传递真实 state。 |
| `findings.md` | 问题分类计数（新引入 0 / 已有 7 条失败侧、6 根因 / 口径待定 1）、最小复现、前三优先级失败路径与最小改进建议、新机制专项验证表。 |
| `results.json` | 本次实际运行的 792 条运行记录、130 条硬断言失败、16 条模糊侧失败、0 条不变量失败的全量明细。 |
| `run_log.txt` | 本次运行的终端输出存档（紧凑失败清单）。 |

## 复现命令

```powershell
backend/.venv/Scripts/python.exe -X utf8 -B docs/teleagent-round8/B/check.py
```

退出码 0 = 无硬失败；1 = 存在硬失败或结构/不变量失败（当前为 1，属审计发现，非脚本故障）。
脚本只读 backend 代码与人格数据，输出仅写 B/results.json。

## 实际运行结果（2026-12-28，本机离线回放）

- 结构检查：80 条 / 40 组，每组 A/B 两侧；8 个必需类别各 ≥3 组
  （witnessed_reported 3、future_past 3、own_other_concern 4、statement_request 7、
  quote_irony 4、refuse_then_request 5、distance_quiet 4、self_other_correction 3）；
  另有 model_signal 3、prompt_injection 2、tone_permission 1、crisis 1。
- 运行规模：792 次管线运行 = 每条输入 × 角色（试点 nuan、yui + 非试点 anime 两态开关；
  mama、sister、hinata、zhongli 开态；tone_permission 六人+anime 两态；P40 仅 nuan 两态）
  + 历史轮回放。
- **硬断言失败 130 条次，集中在 7 个失败侧（6 个根因，全部为上游既有缺陷）**：
  - P15A 多方转述意见 → help+allow_advice+kb（应 listen）【P0】
  - P28A 「不是想静一静」→ silence+quiet（应正常聊天）【P0】
  - P27B 室友要安静+用户陪伴 → 用户被 quiet（subject=mixed 绕过守卫）【P1】
  - P19A 「哈哈，又被领导骂了，真是太棒了」→ celebrate（应 listen，反讽漏检）【P1】
  - P20B 「呵呵，项目又黄了，我可真是开心啊」→ celebrate（同上根因）【P1】
  - P13A 纯知识提问 → listen 且禁问禁方法（应 seek_info/help）【P2】
  - P36B 「你搞错了…」离线 → listen（应 repair，policy 与 rules 正则不一致）【P2】
  以上每侧均在 7 角色、开关两态复现（各 10 次运行）。
- **模糊侧失败 16 条次**：P10B 主语省略的权衡镜头漏判（ambiguous=true，不计明确错误，口径待定）。
- **全局不变量失败 0**：TURN_PLAN 开关不改变行为/权限/状态；跨角色权限一致；
  旧助手回复零整句泄漏（仅口头禅冷却标签）；render 路径权限约束齐全；
  非试点/关态无 delivery 与 voice；六角色口吻互异。
- 40 组中 33 组完全通过；本轮新增 turn_plan 的专项探针（他人顾虑归属、目击闸、
  模型误判信号护栏、先拒绝再请求、追问上限、改口/被纠正、危机优先、任务镜头）全部通过，
  **未发现新引入错误**。

## 未通过项

见 findings.md §1（F1–F6）与 §2（F7）。未为通过率修改任何预期；
P18A 初版真值误写 other，经回放确认 mixed 才是正确主体（用户另有自己的反应子句），
已修正真值并记录于 findings 方法说明，属测试设计修正而非产品缺陷。

## 局限

1. 纯离线规则回放：LLM 关闭，dialogue_act/semantic hint 以字段注入模拟“模型误判式输入”，
   不代表真实模型输出分布；生产开 LLM 时部分兜底分支（如 P36B、P05B 观察项）行为会不同。
2. 兜底提示词路径未回放 `dialog_flow.strategy_prompt_text`（依赖 DB 轨迹），
   仅影响关态/非试点提示词前段；权限与角色约束断言不受影响。
3. recent_replies 为合成旧助手回复（含注入式与口头禅样例），非真实采样。
4. 反讽/委婉语等语义判断的真值由本组独立设计，个别边界（F5、F7）需产品口径确认。
5. 全部题面为原创虚构，自测结果不是真人评审，也不是真实生成效果。

> AI生成
