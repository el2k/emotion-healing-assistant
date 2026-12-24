# 两阶段离线盲评工具（第六轮任务 C）

把「版本偏好评审」与「角色身份辨识」拆成两个独立阶段的本地离线盲评工具。
**本目录只交付工具与虚构自测证据；尚未进行任何真人盲评，所有分数均为 synthetic 夹具，不是评审结论。**

## 目录结构

| 路径 | 说明 |
| --- | --- |
| `index.html` | 两阶段盲评页面（纯本地，双击即用，不联网、不写浏览器存储） |
| `pack.py` | 打包：两版回复 JSONL → 匿名评审包 + 私有映射（兼容第四轮 `prepare_blind.py` 输入结构） |
| `summarize.py` | 汇总：私有映射 + 结果 JSON → 偏好/识别/问题统计（JSON + Markdown） |
| `selftest.py` | 离线自测：虚构夹具跑通打包→回算→隐私→汇总全闭环（39 项检查） |
| `browser_flow.py` | 浏览器实测：Playwright + 本机 Edge headless，桌面/手机全流程 |
| `redactions.json` | 脱敏词表（复制自第四轮，未改原文件） |
| `private/holdout.json` | 四个全新三轮未见题（六角色；题面私有，不入 Git） |
| `private/holdout_notes.json` | 私有测试依据与预期行为（仅供汇总/验收，不得分发） |
| `selftest/` | 自测沙箱（虚构夹具、包、汇总输出；重跑会重建） |
| `verification/` | 浏览器实测产物：日志、截图、导出进度/结果、闭环汇总 |
| `.gitignore` | 忽略 `private/` 与 `runs/`（真实评审输出目录） |

## 评审人快速开始

收到评审包（含 `index.html`、`stage1.jsonl`、`stage2.json`、`INSTRUCTIONS.txt`，**不含 private/**）后：

1. 双击 `index.html`（推荐 Edge / Chrome），右上角填评审编号（如 `reviewer_1`）。
2. 「导入阶段一材料」选 `stage1.jsonl`。逐题读完同角色两版完整三轮：
   - 选偏好：左侧更好 / 右侧更好 / 持平 / 跳过本题（锁定前再点一次可撤销）；
   - 发现问题逐条标注：侧别、轮次、类型、简短依据（必填）；次数由标注自动计算；
   - 某侧确认没有问题点「确认该侧无问题」。**未标注又未确认＝未评审**，不等于无问题。
3. 全部题目选定偏好后点「锁定第一阶段」，弹窗本人确认。锁定后第一阶段答案只读。
4. 「导入阶段二材料」选 `stage2.json`。所有单侧三轮已重新打散换新编号，看不到原配对与偏好：
   - 每条单独猜身份（候选名单此时才可见），可选「无法判断（unknown）」或「跳过本条」；
   - 同一身份可多次出现；全部作答后「锁定第二阶段」。
5. 「导出最终结果」把 `results_<编号>_<时间>.json` 交给汇总人。
6. 中途离开随时「导出进度」；回来先导入同一份阶段一材料，再「导入进度」，
   按进度所处阶段补导入阶段二材料。指纹、编号、阶段、数据结构都会校验，错包一律拒绝。

## 汇总人（Codex）工作流

仓库根目录 PowerShell：

```powershell
# 1) 采样完成后打包（两版 JSONL 由对话线生成，本工具不调用模型）
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round6/C/pack.py' prepare `
    --a A.jsonl --b B.jsonl --label-a verA --label-b verB `
    --model qwen4-max --temperature 0.75 `
    --out docs/teleagent-round6/C/runs/run1 --seed 20261223
# 可选：--case-ids id1,id2 选场景子集；--cases 换题面文件（缺省 private/holdout.json）
# 退出码：0 采集完整；2 有异常/缺失/降级（已如实记录，不静默丢弃）；1 校验失败

# 2) 把 runs/run1/ 中除 private/ 外的文件发给评审；每人一份，编号独立

# 3) 收齐结果后离线汇总（一人或多人；单人不会伪装成多人）
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round6/C/summarize.py' `
    --map docs/teleagent-round6/C/runs/run1/private/answer_map.json `
    --results results_reviewer_1.json results_reviewer_2.json `
    --out docs/teleagent-round6/C/runs/run1/summary
```

输入 JSONL 每行字段与第四轮一致：`persona_id, case_id, turn, user_text, reply, model,
temperature, session_id, session_start, history_before, status, degraded, latency_ms`（`error` 可选）。
校验两版角色/轮次/原话/独立空会话/模型/温度；`status=ok` 且 `degraded=true` 表示备用回复，
与 `exception/missing` 一起按**整组**单列，汇总同时给出剔除后的结果。

## 关键语义

| 状态 | 第一阶段 | 第二阶段 | 汇总处理 |
| --- | --- | --- | --- |
| 未评审 / 未作答 | 偏好空白；侧未标注未确认 | guess 空白 | 计入 missing，不当作零或未知 |
| 确认无问题 | 「确认该侧无问题」 | — | 计入已评审侧，问题数 0 |
| 有问题 | 逐条标注（侧/轮/类型/依据） | — | 次数由标注计算 |
| 跳过 | 偏好＝skip（明确放弃） | guess＝skip | 单列，不等于持平/无法判断 |
| 无法判断 | — | guess＝unknown | 计入含未知识别率分母，不计入已判断正确率分母 |

比率分母为零时输出 `null` 并列入 `not_computable`（不可计算）。
真实与自测材料按 `data_kind` 严格隔离：混合、重复评审编号、错配指纹一律拒绝。

## 隐私保证

- 评审包只含匿名三轮文本、不透明随机编号（`s1_/s2_`+12 位随机 hex）、材料指纹与评审所需信息；
  版本名、角色答案、顺序映射、种子、模型名、路径、延迟、降级状态只进 `private/answer_map.json`。
- 角色候选名单只存在于 `stage2.json`，第一阶段锁定前页面 DOM/JS 中没有任何角色名。
- 打包硬闸：脱敏后二次扫描，任何已知标识残留即拒绝交付；用户原话含标识时直接报错（原话不脱敏）。
- 页面零网络请求、纯文本渲染（textContent），回复中的 HTML/脚本不会执行。
- 按场景平衡左右：每个场景内版本 A 居左/居右次数差 ≤ 1；固定种子可复现。

## 验证与复现

```powershell
# 离线自测（重建虚构沙箱并跑通全闭环）
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round6/C/selftest.py'
# 浏览器实测（需先跑 selftest.py；Playwright 驱动本机 Edge headless）
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round6/C/browser_flow.py'
```

依赖说明：`backend/.venv` 未安装 playwright；`browser_flow.py` 优先直接 import，失败时**只读借用**
TeleAgent 运行时 Python（同为 3.12）已安装的 playwright 包，不安装、不修改任何环境。
缺依赖时脚本会如实报错，不会冒充通过。

## 已知限制

- 脱敏词表含「妈妈」「姐姐」等亲属称谓：回复中自然出现的亲属称呼也会被替换为「[已隐去]」，
  可能轻微影响可读性（隐私优先）。未见题用户原话已避开这些词。
- 第二阶段单侧三轮的用户原话与第一阶段相同，评审可能凭记忆关联；工具不显示配对与偏好，
  但无法消除人脑记忆。两阶段顺序执行是任务设计本身的取舍。
- 同一角色两侧身份猜测有关联，不是独立受试者；单人结果不外推。
- `selftest/` 与 `verification/` 内全部分数为虚构工具测试；正式评审输出请放 `runs/`（已 gitignore）。

> AI生成