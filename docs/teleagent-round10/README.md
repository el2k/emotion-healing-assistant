# 第十轮角色对话 · 换机接手

**停在首版实现通过离线检查、准备交给 TeleAgent 的位置。** 到另一台电脑后，先拉取包含本文件的提交并恢复第九轮修补版对照。三份任务书已经就绪，尚未收到本轮交付。第十轮没有用千问额度，没有真人评分，没有部署。

## 可以直接贴给另一台电脑的 Codex

```text
接续 emotion-healing-assistant 第十轮角色对话，先读 AI_HANDOFF.md、AI_WORKLOG.md 和 docs/teleagent-round10/README.md。先核对工作区，按换机步骤恢复第九轮修补版基线并跑专项测试，再继续改动。检查 A、B、C 的进度。尚未执行就给我文档里的三段转发指令，我自己贴给 TeleAgent。已有成果就复跑检查并独立做技术判断，你负责核心实现、质量控制、后台轨迹、回归与最终验收。不要提前读 C 组题面，不要动 3D 或无关改动。没有旧私有存档也能继续。第十轮付费实测尚未确认，请先完成离线任务。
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

若出现 baseline mismatch，先核对提交和报错的文件。可在包含本说明的原始交接提交另建干净工作树，用该工作树恢复对照。不要重置本机修改或更改校验清单来绕过错误。第十轮集成完成后才运行 `freeze.py eval10 r10`，它会创建新快照，不覆盖现有快照。

### Git 要带走的内容

本次本机工作区同时包含第八、九、十轮尚未提交的变更。要包含根目录 README.md、AI_HANDOFF.md、AI_WORKLOG.md，backend/.env.example、backend/app、backend/tests、frontend/src 中本次改动，以及 docs/teleagent-round8、teleagent-round9、teleagent-round10 的公开文件。**只提交已跟踪文件会漏掉新增的 turn_plan.py、role_attention.py、专项测试和任务书。** 提交前用 `git status --short -uall` 核对新增路径。不要强制添加被忽略的文件。

- 不随 Git 迁移的内容包括 .env、虚拟环境、node_modules、本机数据、.temp、private 和 runs。无需复制这些内容即可完成基线恢复、TeleAgent 分工和离线验收。
- [第九轮公开结论](../teleagent-round9/实测结论.md) 可直接读。第九轮完整 HTML、评分和原始对话仅在原电脑。这里的 [replay.py](replay.py) 只供原电脑离线回放旧样本，另一台电脑可跳过。
- 仅在后续决定实测时，才需要在另一台电脑本地配置项目原有模型凭据。不要把密钥发到聊天或写入 Git。

## 第十轮要验证什么

第九轮 AI 匿名整组偏好 11 胜、7 平、6 负，身份猜对由 22/24 变为 21/24。小窝与雏田容易混淆，姐姐有辨识度但可能替人下判断。仅看角色名字、称谓和固定口癖会高估成效。

重新核对第九轮采样版 72 条轨迹后，12 条用了新增接法，35 条使用原有回应重点，13 条采用口吻，12 条处理纠正或求助。35 条中只有 4 条符合首选线索，其余 31 条转为保守表达。**12/72 只统计了一种路径，不能当作人格参与率。** 保守表达也是给模型的指令，与生成失败时直接发出的模板不同。

本轮先解决一个问题。当角色首选的细节没出现，用户又明确说了其他事，角色能否依据自身倾向挑一个真实细节回应。比如用户同时提到反复练习、选了哪一版、自己很开心，妈妈可以留意投入，姐姐可以留意选择，小窝可以留意开心。没有足够依据时保留普通接话，准确的确认、代写和安静请求不追求差异。

### 已落地

- [role_attention.py](../../backend/app/services/role_attention.py) 识别本轮本人表达，限制引述、假设、跨主体继承。只对相邻且明确的第一人称动作允许有限的感受省略。
- [response_focus.json](../../backend/app/services/response_focus.json) 中六人各有 attention 有序表，首版由 Codex 编写，等待 A 组独立复核。[response_focus.py](../../backend/app/services/response_focus.py) 仅在已有场景没命中首选线索且满足条件时选取另一条。重点和候选只存固定文本或类别，不把用户原话写进新字段。
- [ResponseFocus.vue](../../frontend/src/components/ResponseFocus.vue) 在后台轨迹和推演展示候选与选中项。关闭 `ROLE_ATTENTION_ENABLED=false` 并重启后端可独立关闭新增行为。试点仍限小窝、柚子、妈妈、姐姐、雏田、钟离。
- [新增测试](../../backend/tests/test_round10_attention.py) 19 项通过，完整后端 677 项通过，前端构建通过。现有依赖弃用与构建体积警告仍在。模拟换机时用可入 Git 的源文件和本机 Python 环境验证了基线恢复和专项测试。
- 旧输入按第九轮修补后代码重放，72 轮中 29 轮有场景选择。打开新逻辑后命中 4 → 21，新增回忆 6、旁观 11。其余 43 轮未走该场景分支。行为、权限、关系阶段、事实主体和限制未变。只有三组用户输入产生变化，复用于多人；这是规则回放，不能证明真实对话更好。

## TeleAgent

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

## 三组交付后，由 Codex 继续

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

4. 有新采样授权后，再按第九轮 collect_live.py 和 verify_sample.py 的隔离方式适配第十轮路径、版本和题库。旧脚本写死了第九轮，不直接运行。原有 144 条授权已用于第九轮。本轮可选完整 144 条，或先对三名重点角色采 72 条。未经确认不新增付费请求。
5. 先锁定匿名整组偏好，再猜单侧身份，最后看同题六人究竟选了什么、证据是否正确。分开记录 AI 与真人结果、含模板与剔除模板结果。若身份更好认但越界、事实错误或代写失败增加，继续保留六人试点。更新本文件、AI_HANDOFF.md 与 AI_WORKLOG.md。
