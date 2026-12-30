# 第十轮角色对话 · 换机接手

**第十轮 A、B、C 已由 Codex 接手完成并集成，停止重复派单。** 第九轮修补版和第十轮集成版已在本机冻结。[千问 144 条实测和 AI 自评](实测结论.md)已完成。新版 7 胜、7 平、10 负。采样后修补了代写分流，713 项后端测试通过。保留六人试点。未做真人评分、未部署。

## 采样前离线交付

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| A 六人角色设计 | 6 个片段共 36 个对照。真实中性流程 15 次采用候补、3 次原规则先处理、12 次保守回应、6 次未进入该场景 | [取舍与对换](A/design.md) · [口径](A/README.md) |
| B 反例审计 | 30 对 × 7 人，420 次开关比较。修补了 7 次新路径和 2 次原路径误命中。复测硬失败 0，初筛 137 次中 127 次有据选取，10 次混合情绪被保守拦截 | [发现](B/findings.md) · [原始失败](B/before.json) · [复跑结果](B/results.json) |
| 集成回归 | 专项 45 项、后端全量 703 项通过。旧输入 72 轮离线回放不变量通过。前端沿用接手复核已构建的版本 | [专项测试](../../backend/tests/test_round10_attention.py) |
| C 匿名评审 | 冻结后制作本机私有输入，38 项占位自测通过。24 对、48 个单侧、144 条逐条对账。AI 和真人各有三阶段空表 | [使用方法](C/README.md) · [评审规程](C/REVIEW_PROTOCOL.md) |

同一 Codex 承担实现与出题，未实现独立会话隔离。先冻结后出题，未按私有题面调参。真实评审须由未看过题面和映射的评审者进行。第三阶段横向表由协调人分阶段发放。现有数字只说明规则与打包链路在这些输入下的表现。

### 离线复核

```powershell
$python = 'backend/.venv/Scripts/python.exe'
& $python -B -X utf8 docs/teleagent-round10/A/check.py
& $python -B -X utf8 docs/teleagent-round10/B/check.py
& $python -B -X utf8 docs/teleagent-round10/compare_design.py
# 最后一项仅在有本地私有输入的机器执行
& $python -B -X utf8 docs/teleagent-round10/C/check.py
```

本机已冻结 .temp/trial-eval10/ 中 r9 的 118 个文件和 r10 的 119 个文件，不要重复创建或覆盖。当前工作区包含采样后补丁，重新冻结得到的代码与实测版不同。换机可以恢复 r9，历史 r10 必须用原电脑的冻结副本。只用 Git 无法带走真实题面。

### 接手复核记录（集成前）

- “老师说，我练了三遍，我很开心”中的第一人称归属不明。原场景和候补选择都做检查，避免将练习归给用户。“我练了三遍，很开心的是她”保留投入，排除她的开心。“我练了三遍，挺开心的”仍能接住用户自己的开心。
- 上游误报喜讯时，“我没收到回信”不能靠“回信”二字命中进展。对否定和肯定并存的句子采取保守表达，只为另有依据的部分高兴。轨迹显示“归属待确认”或“结果含否定”。这两处保护独立于角色候补开关，未修改上游行为分类或权限。
- 40 项专项、698 项后端测试及前端构建通过。第九轮 72 条本地回放的线索选择和权限检查结果与首版相同。当前仅有离线证据，口吻和辨识度仍需独立评审。

## 可以直接贴给另一台电脑的 Codex

```text
接续 emotion-healing-assistant 第十轮。先读 AI_HANDOFF.md、AI_WORKLOG.md、docs/teleagent-round10/README.md。三组已完成，不要重新派单。核对已冻结版本与本机私有输入的可用性，复跑公开检查。先读 docs/teleagent-round10/实测结论.md。本轮 144 条已用完，继续做新题的代写可靠性和无依据推断验证，不重复采样。不要把私有材料写入 Git，不要改动 3D。
```

## 换机步骤

本机验证环境是 Windows PowerShell、Python 3.12、Node.js 22。所有命令从仓库根目录开始。先运行 `git status --short`，确认拉到了本次提交，保留另一台电脑已有改动。虚拟环境不存在时创建，已有可用环境则跳过安装。

```powershell
git log -1 --oneline
git status --short
py -3.12 -m venv backend/.venv
$python = 'backend/.venv/Scripts/python.exe'
& $python -m pip install -r backend/requirements.txt pytest pytest-asyncio
& $python -X utf8 -B docs/teleagent-round10/freeze.py eval10 r9
Push-Location backend
.\.venv\Scripts\python.exe -X utf8 -B -m pytest tests/test_round10_attention.py -q
Pop-Location
```

**先看到 Frozen r9 118 或 Verified r9 118，再让其他会话改代码。** 首次运行会在本机 .temp/trial-eval10/r9/ 创建隔离副本。重复执行只核验已保存的对照。已有第九轮修补版与第十轮开工前的工作区一致，早于本次开发。提交 5344bd6 只到第七轮，不能直接用它对照。恢复脚本用 [文件校验清单和三处差异](r9-baseline.json) 还原提交前的 118 个源文件，统一 LF 换行并逐个检查，无需联网、密钥或数据库。不写 backend 源文件。

工作区文件已更新时，脚本会从本地 Git 的 `39b629f` 读取对应原文件，再按同一清单验证。无需切换分支或重置修改。若浅克隆缺少该提交，请在包含交接提交的完整克隆中恢复。若出现 baseline mismatch，先核对提交和报错文件，不要更改校验清单绕过错误。第十轮集成完成后才运行 `freeze.py eval10 r10`，它会创建新快照，不覆盖现有快照。

### Git 要带走的内容

第八、九轮和第十轮首版已纳入 `39b629f`。有新交付时先用 `git status --short -uall` 核对 A、B、C 目录中的新增公开文件，再对比两台电脑的 `git log -1 --oneline`。只提交已跟踪文件会漏掉新增交付。不要强制添加被忽略的文件。C 组真实题面留在出题机，实测时在有本地题库的机器上执行，或单独私下迁移。

- 不随 Git 迁移的内容包括 .env、虚拟环境、node_modules、本机数据、.temp、private 和 runs。无需复制这些内容即可完成基线恢复、TeleAgent 分工和离线验收。
- [第九轮公开结论](../teleagent-round9/实测结论.md) 可直接读。第九轮完整 HTML、评分和原始对话仅在原电脑。这里的 [replay.py](replay.py) 只供原电脑离线回放旧样本，另一台电脑可跳过。
- 仅在后续决定实测时，才需要在另一台电脑本地配置项目原有模型凭据。不要把密钥发到聊天或写入 Git。

## 第十轮要验证什么

第九轮 AI 匿名整组偏好 11 胜、7 平、6 负，身份猜对由 22/24 变为 21/24。小窝与雏田容易混淆，姐姐有辨识度但可能替人下判断。仅看角色名字、称谓和固定口癖会高估成效。

重新核对第九轮采样版 72 条轨迹后，12 条用了新增接法，35 条使用原有回应重点，13 条采用口吻，12 条处理纠正或求助。35 条中只有 4 条符合首选线索，其余 31 条转为保守表达。**12/72 只统计了一种路径，不能当作人格参与率。** 保守表达也是给模型的指令，与生成失败时直接发出的模板不同。

本轮先解决一个问题。当角色首选的细节没出现，用户又明确说了其他事，角色能否依据自身倾向挑一个真实细节回应。比如用户同时提到反复练习、选了哪一版、自己很开心，妈妈可以留意投入，姐姐可以留意选择，小窝可以留意开心。没有足够依据时保留普通接话，准确的确认、代写和安静请求不追求差异。

### 首版记录（集成前）

- [role_attention.py](../../backend/app/services/role_attention.py) 识别本轮本人表达，限制引述、假设、跨主体继承。只对相邻且明确的第一人称动作允许有限的感受省略。
- [response_focus.json](../../backend/app/services/response_focus.json) 中六人各有 attention 有序表，现已采用 A 组复核后的配置。[response_focus.py](../../backend/app/services/response_focus.py) 仅在已有场景没命中首选线索且满足条件时选取另一条。重点和候选只存固定文本或类别，不把用户原话写进新字段。
- [ResponseFocus.vue](../../frontend/src/components/ResponseFocus.vue) 在后台轨迹和推演展示候选与选中项。关闭 `ROLE_ATTENTION_ENABLED=false` 并重启后端可独立关闭新增行为。试点仍限小窝、柚子、妈妈、姐姐、雏田、钟离。
- [新增测试](../../backend/tests/test_round10_attention.py) 19 项通过，完整后端 677 项通过，前端构建通过。现有依赖弃用与构建体积警告仍在。模拟换机时用可入 Git 的源文件和本机 Python 环境验证了基线恢复和专项测试。
- 旧输入按第九轮修补后代码重放，72 轮中 29 轮有场景选择。打开新逻辑后命中 4 → 21，新增回忆 6、旁观 11。其余 43 轮未走该场景分支。行为、权限、关系阶段、事实主体和限制未变。只有三组用户输入产生变化，复用于多人；这是规则回放，不能证明真实对话更好。

## TeleAgent

以下为本轮原始任务书归档，已由 Codex 承接，无需再次执行。

<details><summary>历史转发指令</summary>

同一项目下开三个独立会话。A、C 可用千问，B 可用 Kimi。以下各复制一段即可。C 组请直接开全新会话，只发 C 指令。

**A · [角色关注点与表达设计](任务A.md)**

```text
你负责第十轮 A 组。在本项目完整读取 docs/teleagent-round10/任务A.md 并直接执行。独立复核六人面对多条真实线索时的选择，尤其区分小窝、雏田、姐姐。完成配置候选、原创对照、检查脚本和复盘，只写本组目录，无需调用项目模型。
```

**B · [独立反例审计](任务B.md)**

```text
你负责第十轮 B 组。在本项目完整读取 docs/teleagent-round10/任务B.md 并直接执行。独立设计最小对照，离线复跑真实决策代码，查找错误归属、忽略否定、越权和轨迹问题。保留失败案例，只写本组目录，不改生产代码。
```

**C · [独立评审材料](任务C.md)**

```text
你负责第十轮 C 组。直接读取 docs/teleagent-round10/任务C.md，仅按该文件允许的范围独立出题、制作双阶段盲评与同题横向检查材料，完成离线占位验证。不要读取项目实现、历史题面、其他任务和评审结论。只写本组目录，不公开题面或答案。
```

</details>

## 验收清单与后续实测

本轮已完成离线验收、采集和 AI 自评。真人评审待进行。

1. 复跑 A、B、C 各自的 check.py。核对 A 的角色顺序与证据，按具体问题合并。先查 B 的主体误判和权限变化，保留反例。C 的新题只做结构检查，在两版冻结前不查看内容。
2. 检查选择的线索是否真正进入提示、是否误引助手旧话、是否影响用户声明的边界。对同一输入比较开关两侧的建议、追问、知识检索、事实主体和关系状态。确认普通、流式、管理推演和轨迹一致。
3. 进行全量离线回归。新环境首次构建前在 frontend 下运行 npm ci，沿用已安装的依赖时跳过该行。

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -X utf8 -B -m pytest -q
Pop-Location
Push-Location frontend
npm ci
npm run build -- --outDir ../.temp/round10-verified
Pop-Location
```

4. 本机用 `backend/.venv/Scripts/python.exe -B -X utf8 docs/teleagent-round10/score_trial.py` 复核已锁定结果。只使用 eval10q 正式批次，不混入 eval10 首次请求的失败记录。不要覆盖样本或重排评分。
5. [结果和遗留问题](实测结论.md)包含模板比例、身份混淆和修补范围。后续独立评审使用匿名文件。任何新付费采集需另行确认。
