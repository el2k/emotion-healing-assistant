# 第八轮 TeleAgent 并行任务 · C 组：独立盲评材料和打包验证

## 边界与独立性

- 仅修改 `docs/teleagent-round8/C/`，未触碰后端、前端、共享文档、Git 历史或配置，未清理其他会话改动。
- 未阅读 A/B 组成果、当前实现、开发回放、历轮 private/runs 与实测题面；仅参考第六轮 `pack.py` 与第七轮 `check.py` 的公开输入输出合同及脱敏工具。
- 未调用真实模型，未运行 `collect_live.py`，未消耗项目额度，未部署或提交。
- `index.html` 与 `redactions.json` 按原样从第六轮 C/ 复制到本目录，作为打包合同附件与脱敏工具，未读取历史评审原文。

## 生成物

| 路径 | 性质 | 说明 |
| --- | --- | --- |
| `private/holdout.json` | 创作题库 | 6 角色 × 4 原创场景 × 3 轮，符合第六轮 pack.py 输入合同 |
| `private/holdout_notes.json` | 创作评判依据 | 逐轮事实主体/实际意愿/建议权限/明确错误/可接受表达，含两阶段规程、身份锚点、真人与 AI 模板及失败记录栏 |
| `check.py` | 离线自测脚本 | 用虚构占位回复验证匿名打包与映射，不调用真实模型 |
| `REVIEW_PROTOCOL.md` | 公开评审规范 | 两阶段盲评流程与通用口径，不含题面/依据/映射 |
| `index.html` / `redactions.json` | 合同附件 | 原样复制自第六轮，评审 UI 与脱敏配置 |
| `.gitignore` | 忽略规则 | 忽略 `private/`、`runs/`、`__pycache__/` |
| `private/check_detail.json` | 自测细节（运行后生成） | 含失败样例与负向记录，仅私有 |
| `runs/compat_selftest/` | 虚构占位运行产物（运行后生成） | 带 `.synthetic_placeholder_only` 标记，非真实采样 |

数据性质声明：题库与评判依据为**创作**；`check.py` 使用**虚构占位**回复做规则回放式链路验证，**不是**真实模型生成效果，也**不是**真人评审结论。

## 复现命令（仓库根目录 PowerShell）

```powershell
# 1) 先验证私有/运行目录被忽略（生成私有材料前已执行）
git check-ignore -v docs/teleagent-round8/C/private/holdout.json docs/teleagent-round8/C/runs/x

# 2) 离线匿名打包与映射自测（仅虚构占位，不调用真实模型）
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round8/C/check.py'
```

`check.py` 运行时把第六轮 `pack.HERE` 重定向到本轮 C/（不改工具文件），输出根限定在本目录；
只清理自带 `.synthetic_placeholder_only` 标记的虚构目录，绝不删除已有真实采样目录。

## 实际运行结果

`check.py` 退出码 0，**28/28 项通过**（虚构占位链路自测，非真实模型/真人评审）：

- 题面合同：6 角色、4 场景 × 3 轮（12 条用户原话）、四类情境齐全互不重复。
- 评判依据：12 轮字段齐全、建议权限与多义标注自洽、身份锚点覆盖六人、真人与 AI 模板及失败记录栏齐备。
- 原话身份扫描 12 条无泄漏；四场景两两比对 6 对，无 >=8 字公共片段。
- 打包链路：2 版 × 72 条占位回复 → 第一阶段 **24 组**、第二阶段 **48 段**、**144/144** 条逐条哈希对账一致。
- 场景内左右平衡 max_diff=0；两版各 24 会话且不相交；72 轮用户原话逐字不改；采集报告完整无降级/异常/缺失；包文件指纹与私有映射一致；评审 UI 与说明随包产出。
- 角色自称脱敏正向样例：注入自称回复被脱敏 redaction_count=3，匿名正文不残留标识。
- 负向样例 6 项（篡改原话／首轮非空历史／重复记录／会话复用／原话含身份词／两版会话复用）均被现有工具按预期拒绝。
- 公开文档（README/评审规范）无题面与场景编号泄漏；`.gitignore` 忽略 `private/` 与 `runs/`。
- `git check-ignore -v` 确认 `private/holdout.json`、`private/holdout_notes.json`、`private/check_detail.json`、`runs/...` 均被本目录 `.gitignore` 命中；`git status` 仅显示本组 C/ 为未跟踪，未提交。

## 未通过项与局限

- 无未通过项（28/28）。
- 自测使用**虚构占位**回复做规则回放式链路验证，**不是**真实模型生成效果，也**不是**真人评审结论；后续 144 条真实新旧版本回复仍需另行采集，本轮未调用真实模型、未消耗额度。
- 题库与逐轮评判依据为**创作**，属主观边界口径，允许多种自然好答案，非唯一标准答案或角色台词。
- `pack.py` 为第六轮工具，经运行时 `HERE` 重定向复用，未修改工具文件；`index.html`/`redactions.json` 原样复制。本轮仅校验其存在与输入输出合同，未在真实浏览器中走查评审 UI 交互。
- 左右平衡由种子决定，本种子 max_diff=0，换种子仍满足每场景差 <=1 的合同。
- 工作区中 C/ 以外的 backend/frontend 等改动来自其他并行会话，本组未触碰、未清理、未回退。

> AI生成
