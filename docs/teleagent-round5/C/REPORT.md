# 任务 C：本地真人盲评页面交付报告（第五轮）

日期：2026-12-23
工作区：`C:\Users\hmx\Desktop\emotion-healing-assistant`
唯一写入目录：`docs/teleagent-round5/C/`
基准 Git HEAD：`094b62fe3f7ebfcc83dbe7542987fbf93ef775f3`（工作区存在其他会话的大量未提交改动，本任务未触碰）

## 1. 范围与结论

交付一个独立、离线、双击即用的真人盲评页面 `index.html`，兼容第四轮盲评数据格式：

- 文件选择导入 `material.jsonl`，硬校验重复编号、三轮结构、必要字段与 data_kind 一致性；
- 桌面左右等宽、手机按每轮对齐比较；用户原话每轮只出现一次；左右顺序完全以材料为准；
- 虚构演示与正式评审醒目标识；默认不预填任何分数；身份候选在选定整体偏好前不展示；
- 整体偏好（左 / 右 / 持平 / 跳过）→ 两侧身份猜测（正式六角色中文名 + unknown；自测按原说明 nuan/yui）→ 7 类 × 两侧计数 → 备注；
- 空白 / 0 / unknown / 跳过四态严格区分；批量置零必须本人点击确认，且保留已填数值；
- 自然度标签（机械复述 / 重复表态 / 强行追问 / 无依据补写）只追加备注，不动标准列；
- 上一题 / 下一题 / 下一未完成 / 未完成筛选 / 进度条 / 随时修改 / 带确认的清空；
- 进度导出 / 导入为本地 JSON，绑定材料 SHA-256 指纹与评审编号，跨材料、跨评审一律拒绝；
- 导出 UTF-8（BOM）CSV：19 列标准表头、全量 item_id、未评分空值、RFC4180 转义、公式前缀防护；
- 零网络请求、零外部依赖、零浏览器存储；材料纯文本渲染，HTML/脚本注入不执行。

**真人盲评尚未进行。本目录所有评分、导出物与截图中的分数均为虚构工具测试数据，不构成任何评审结论。**
正式两版 288 条回复采集与两名评审打分仍等待 Codex 统一安排。

## 2. 文件清单

| 文件 | 用途 |
| --- | --- |
| `index.html` | 盲评页面（纯本地 HTML/CSS/JS，约 1000 行，双击即用） |
| `verify.py` | 离线验证：虚构夹具生成、静态审计、浏览器产物复核（含第四轮 load_scores 只读校验） |
| `browser_flow.py` | 浏览器实测：Playwright + 本机 Edge headless 全流程驱动 |
| `README.md` | 评审人使用说明与复现命令 |
| `REPORT.md` | 本报告 |
| `verification/verification.json` | 13 项检查的实际结果（当前 13/13 通过） |
| `verification/browser_log.json` | 浏览器实测真实观测记录 |
| `verification/scores_selftest.csv` / `progress_selftest.json` | 自测材料（虚构）的实测导出物 |
| `verification/scores_formal_fake.csv` / `progress_formal_fake.json` | 虚构正式夹具的实测导出物（含未评分空值行） |
| `verification/desktop.png` / `mobile.png` | 桌面 1440px 与手机 390px 实测截图 |
| `verification/work/` | 临时夹具：第四轮 reviewer_1 材料副本、改动指纹副本、虚构正式夹具、5 个坏材料 |

## 3. 实际验证结果

运行命令（仓库根目录 PowerShell，项目解释器）：

```powershell
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round5/C/browser_flow.py'
& 'backend\.venv\Scripts\python.exe' -X utf8 -B 'docs/teleagent-round5/C/verify.py'
```

`verify.py` 当前 **13/13 通过**，逐项为：

| 检查 | 实际结果 |
| --- | --- |
| 夹具生成（临时副本） | 通过；第四轮原文件只读未改动 |
| index.html 静态审计 | 通过；无外部资源/网络/存储 API；SCORE_FIELDS 与第四轮逐列一致；六角色中文名与 personas.py 一致 |
| 页面纯 JS SHA-256 | 6 组输入（含空串、中文、千字长文、CRLF）与 Python hashlib 完全一致 |
| CSV 转义与公式前缀 | 10 组断言通过（= + - @ Tab 前缀、逗号、双引号、换行、中文、空值） |
| 自测材料完整流程 | 导入 2 条、虚构标识、无预填、身份锁定且候选名不提前出现、用户原话每轮一次、左右顺序与材料一致、撤改保留已填、批量置零（12 空白置 0、已填 2/1 保留）、清空确认、进度恢复与快照逐字段相等 |
| 跨材料 / 跨评审拒绝 | 改动指纹副本导入进度被拒（「材料指纹不一致」）；编号改为 reviewer_2 导入被拒（「评审编号不一致」）；当前评分均未被污染 |
| 坏材料拒绝 | 重复编号、两轮结构、坏 JSON、缺字段、混合 data_kind 共 5 类全部拒绝，当前材料不受影响 |
| 虚构正式夹具 | 六角色候选正确；`<img onerror>` 注入按纯文本渲染（子元素 0、文本逐字相等、window 未被污染）；未评分两行全空值 |
| 桌面 / 手机布局 | 1440px 与 390px 下每轮左右等宽同排、用户原话跨整行、无横向溢出（几何断言 + 截图视觉复查通过） |
| 零网络请求 | 全程 0 个 http(s) 请求 |
| 导出 CSV | 两份导出均通过第四轮 `load_scores` 只读校验；BOM、表头、全量 item_id、空值、转义、公式前缀逐项断言通过 |
| 进度文件 | 指纹、评审编号、skip 状态、原始备注（无公式前缀污染）均正确 |
| 截图 | desktop.png / mobile.png 已保存并视觉复查通过 |

测试过程中发现并修复的真实问题（保留记录，不冒充一次成功）：

1. 首轮截图暴露提示浮层堆叠遮挡正文 → 页面改为最多同时 2 条 toast；截图前清理浮层并回顶部重拍，第二轮视觉复查通过。
2. 坏材料导入失败时错误只写在隐藏的导入面板 → 增加同步 toast 提示。
3. 测试脚本自身两处缺陷（Download.saveAs 应为 save_as；toast 限数后按计数等待失效）已修复，失败当时均如实记录在 browser_log.json。

## 4. 关键设计决定

- **跳过的 CSV 表示**：第四轮 `summarize_review.py` 的 overall_winner 只接受 left/right/tie/空白。
  为不破坏汇总口径，跳过导出为偏好空白 + 备注自动追加 `[整体偏好：跳过]`；进度 JSON 完整保留 `skip`。
  汇总人如需统计跳过数，按该备注标记识别（本轮未改汇总脚本）。
- **材料指纹**：对去 BOM、统一 LF 后的材料全文做 SHA-256；纯 JS 实现，不依赖 file:// 下可能受限的 crypto.subtle。
- **公式前缀防护**：以 `= + - @ Tab CR` 开头的单元格加 `'` 前缀（OWASP 惯例），只影响 CSV 呈现，进度 JSON 保留原文。
- **身份锁定**：选定整体偏好前，身份候选、计数、标签区均不渲染候选内容，避免提前暗示。
- **进度不落地浏览器存储**：完全靠导出/导入 JSON，规避 file:// 下 localStorage 的不稳定性。
- **解释器**：全部脚本用 `backend\.venv\Scripts\python.exe -X utf8 -B` 运行。该 venv 未装 playwright，
  `browser_flow.py` 只读借用 TeleAgent 运行时 Python（同为 3.12.13）已安装的 playwright 包驱动本机 Edge，
  未安装任何依赖、未修改任何环境。MCP 浏览器工具因默认查找 Chrome（本机未安装）不可用，故改用脚本驱动。

## 5. 给 Codex 的已验证 / 未验证清单

**已验证（虚构数据实测）**

- 第四轮 reviewer_1 自测材料导入、评审、导出全链路；导出 CSV 通过 `load_scores`；
- 正式六角色候选与中文名（与 personas.py 核对）；自测候选按原说明 nuan/yui；
- 重复编号 / 非三轮 / 坏 JSON / 缺字段 / 混合 data_kind 拒绝；
- 无预填、身份锁定、左右顺序、用户原话单次呈现、纯文本渲染与注入安全；
- 跳过、撤改、批量置零（保留已填）、清空确认、未完成筛选与导航；
- 进度导出/导入逐字段还原；跨材料、跨评审编号拒绝；
- 桌面 1440px / 手机 390px 每轮对齐等宽、无横向溢出；零网络请求、零浏览器存储；
- CSV 的 BOM / 表头 / 全量 item_id / 空值 / 中文 / 逗号 / 换行 / 双引号 / 公式前缀。

**未验证（需后续安排）**

- 正式 48 配对（288 条回复）真实材料尚未采集，页面未在正式规模材料上实测（当前实测 2~3 条；48 题导航渲染未压测）；
- 真人盲评未进行，无任何真人评分、胜率、辨认率结论；
- 仅在 Edge headless 实测；Chrome / Firefox / Safari 与真实手机触屏未实测（手机为视口模拟）；
- 公式前缀防护未在真实 Excel 中打开验证（按 OWASP 惯例实现）；
- 跳过标记的汇总统计需汇总侧约定（本轮未改 summarize_review.py）；
- 长时间评审的内存占用未测。

## 6. 边界确认

- 只写入 `docs/teleagent-round5/C/`（含临时夹具、报告、测试与验证产物）；
- 未改动现有源码、正式角色卡、其他会话目录、AI_WORKLOG、AI_HANDOFF、Git 历史、Docker、数据库；
- 第四轮文件仅只读引用（reviewer_1 的 material.jsonl 与空白 scores.csv、prepare_blind/summarize_review 的函数）；
  未读取 private/ 答案映射，未读取 reviewer_2 分数；
- 未调用远程模型或付费服务，未读取密钥与真实用户数据；全部测试文本为虚构；
- 未执行 git 提交 / 还原 / 清理 / 推送。

> AI生成