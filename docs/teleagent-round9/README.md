# 第九轮 · 角色的回应选择与质量控制

[实测结论](实测结论.md) · [上一轮](../teleagent-round8/实测结论.md) · [行为选择](../../backend/app/services/turn_plan.py) · [回归测试](../../backend/tests/test_round9_approach.py)

## 已完成

| 交付 | 验收与使用 |
| --- | --- |
| [A 人格行为](A/README.md) | 48 行设计样例通过结构检查。根据六人各自的关注点重写可执行的短指令，未将样例写入回复库。 |
| [B 重复分析](B/README.md) | 34 项自测通过，复算了第八轮的历史数据。B/findings.md 分析的是上一轮，当前数字见本轮实测结论。 |
| [C 盲评材料](C/README.md) | 34 项虚构占位验证通过。本机 eval09 另有 144 条真实可见回复，原文与匿名包未纳入 Git。 |

角色接法位于 `backend/app/services/response_focus.json` 的 approaches 字段。生成前先判断事实和权限，再为当前场景选择一条指令。明确求助、倾听、权衡顾虑、自行纠正和部分认同可以分别配置。已有具体回应重点时不再叠加通用倾听指令。保留限制和关系距离，跳过与代写冲突的情境示范。

普通和流式生成使用相同的条件检查。对超出许可的建议或追问，部分受限场景可以使用一次重写机会，与事实修订共用上限。只向重写模型说明需改进的地方，不加入失败草稿。轨迹记录接法、重写及降级原因。识别发给收件人的消息时，优先以用户说过的事实为依据，避免把助手此前的建议写成用户要求。

## 离线核对

以下命令从项目根目录执行，不会产生千问请求。存档检查依赖本机私有文件和临时数据库。评分已锁定，复核时不重排。不要重新运行实测采集覆盖存档。

```powershell
$python = 'backend/.venv/Scripts/python.exe'
& $python -X utf8 -B docs/teleagent-round9/verify_sample.py
& $python -X utf8 -B docs/teleagent-round9/replay.py
& $python -X utf8 -B docs/teleagent-round9/A/check.py
& $python -X utf8 -B docs/teleagent-round9/B/check.py
& $python -X utf8 -B docs/teleagent-round9/C/check.py
Push-Location backend
.\.venv\Scripts\python.exe -X utf8 -B -m pytest -q
Pop-Location
Push-Location frontend
npm run build -- --outDir ../.temp/round9-verified
Pop-Location
```

本次后端 658 项通过，前端构建通过。旧审计 792 次执行，无硬失败或不变量失败。一个省略主语的顾虑输入产生 16 项跨配置歧义差异，未误开建议权限。依赖弃用和前端分包体积警告仍在。

## 后续接手

- 以本轮完成修补的工作区为下一轮基线。两版实测快照及 manifest 在本机 `.temp/trial-eval09/`。冻结后修补没有写回实测副本。当前 Git 提交早于第八轮。
- 先验证小窝、雏田、姐姐在同题中选择的具体细节。统计各接法实际触发次数和输出是否遵守，再比较自然度。代写和更正的主要指标是事实正确、任务完成，允许措辞相近。
- 新题应独立准备。eval09 题面已经用于调试，只可作历史回归。部署前重点复查可行性问题、含更正的多轮代写、明确不想被追问和收件人问句。未部署，未提交。
