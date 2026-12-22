# 晴夏 VRM 专业资产检测 · v2 与备份对比

日期：2026-12-22　执行：TeleAgent（当前会话，B 级记录，由 Codex 统一登记台账）
工具：[tools/avatars/inspect_vrm.py](../../tools/avatars/inspect_vrm.py)（仅 Python 标准库，只读，无网络、无安装）

**性质声明**：本报告全部结论来自对文件字节与结构的静态解析。字段存在、绑定有效、preset 覆盖齐全，都**不等于**眨眼、口型、视线、弹簧物理、动作已在运行时验证。运行时验收与美术判断仍需实机和人工完成。本次未修改任何模型，未改台账，未触碰工作区其他并发改动。

## 1. 检测对象

| 文件 | 大小（字节） | SHA-256 |
| --- | --- | --- |
| 备份 `docs/avatars/backups/yui-summer-formal-80c2dfa0.vrm` | 13,047,356 | `80c2dfa0408cc3638dcf02fc0403042a6751d63a50b928a2a7d65d5f9046583c` |
| 当前正式 `frontend/public/models/yui-summer.vrm` | 13,244,420 | `7e7b83e98d92ad77ba74fe01bb9d19dfcbafd4ff7494614fb58b4c2a2301d6dc` |
| 候选 `docs/avatars/candidates/yui-summer-v2.vrm` | 13,244,420 | 与当前正式**逐字节相同**（Get-FileHash 复核一致） |

复现命令（项目根目录）：

```powershell
python -X utf8 tools/avatars/inspect_vrm.py docs/avatars/backups/yui-summer-formal-80c2dfa0.vrm frontend/public/models/yui-summer.vrm --diff-geometry
```

## 2. 精简基线（两份文件除注明外完全一致）

- 容器：GLB v2，generator `UniGLTF-2.38.1`；JSON chunk 111,328→111,356 B，BIN 12,936,000→13,133,036 B（+197,036）。
- VRM：**0.x，specVersion `0.0`（草案命名）**；扩展 `VRM`、`KHR_materials_unlit`、`KHR_texture_transform`。
- 规模：196 节点、3 网格、13 材质、14 纹理、14 图片、2 skin、0 动画（动作在外部 VRMA）。
- 网格：Face 8 primitive（4,167 顶点共用，57 形态键）；Body 6 primitive；Hair 1 primitive。
- 三角形：Face 7,206；Body 39,790；Hair **78,944→83,840**；总计 **125,940→130,836（+4,896，+3.9%）**。头发占比 62.5%→64.1%。
- Skin：skin0 186 关节（Face）；skin1 192 关节（Body+Hair）；IBM 齐全且数量匹配。
- Humanoid：54 骨，15 根必需骨骼齐全，节点引用全部有效。
- 表情：18 组、14 条 morph 绑定，**绑定目标全部有效**（mesh/morph 索引均在界内，权重合法）。
- 弹簧骨：5 组共 21 骨（Bust 2、TopsUpperArm 6+6、Skirt 6、Ponytail 1）；碰撞组 12、碰撞体 28，节点引用全部有效。
- firstPerson：存在，3 条 mesh 标注。**lookAt：不存在**（见缺陷 D1）。
- 材质：8 个 `KHR_materials_unlit`（面部件）+ 5 个 `pbrMetallicRoughness`；**无 MToon**。
- 纹理：全部 ≤1024×1024（最大为面部皮肤 1024×1024），无超规格贴图。
- 许可 meta：`CC_BY_SA`、Everyone、商用允许，署名作者 edisonlee55 (Alice Chan) / Yui summer adaptation，与 CC BY-SA 4.0 派生链一致。
- 结构健康：容器长度/对齐、buffer/bufferView/accessor 边界、节点可达性与环、退化三角形、POSITION 及形态键 NaN/Inf、min/max 一致性——**全部通过，0 ERROR**。

## 3. 可验证差异（`--diff-geometry` 逐字节证据）

v2 相对备份的实际数据变更，可与生成脚本声明逐项对照：

| 部位 | 证据 | 与声明对照 |
| --- | --- | --- |
| Face 基础几何 | POSITION 最大位移 0.001494（约 1.5 mm），8,049/12,501 分量变更 | 「收紧下颌/嘴角/脸颊」确有几何改动；幅度小，视觉效果需人工判断 |
| Face 形态键 | 57 个中 56 个逐字节变更（索引 11 未变） | 表情随基础几何同步重烘焙，绑定未破坏 |
| Body prim3（Summer-cotton，16,646 三角） | POSITION 最大位移 0.008（8 mm），6,284/28,254 分量变更 | 「后领抬高/领结加厚/裙褶」落在该 primitive；其余 Body primitive（皮肤/鞋/Pearl white×2）逐字节未变 |
| Hair | 顶点 40,992→43,512，三角 +4,896，indices 变更 | 「马尾主束 19→22 + 碎发」确为拓扑级改动 |
| 贴图 | 仅 image[12] `Combed chestnut` 变更（312,354→308,655 B），其余 13 张逐字节一致 | 「发丝高光/粗糙度」对应头发贴图重烘 |
| meta.title | 备份 `Yui - Sunny Summer (…)` → 当前仍为 `Yui - Sunny Summer v2 candidate (…)` | 见缺陷 D5 |

## 4. 缺陷与优先级

**无 P0**：两份文件均 0 ERROR，无结构损坏、无无效绑定、无必需骨骼缺失。

### P1 · 功能风险（建议纳入下一轮 Blender 候选）

- **D1 视线数据缺失（WARN `LOOKAT_MISSING`，两份均有）**：LookUp/Down/Left/Right 四个表情组均 0 morph 绑定，且文件无 `lookAt` 扩展数据。视线完全依赖运行时骨骼代码（`vrmRig.js`），静态无法证明有效。处置：先确认运行时视线链路；若希望查看器通用兼容，导出时经 VRM 插件补 lookAt；无论哪条路，眼神需逐项实测。
- **D2 马尾弹簧链过短且无碰撞（INFO `SPRING_NO_COLLIDER` + `SPRING_PARAM_RANGE`）**：Ponytail 组仅 1 根弹簧骨，未引用任何碰撞组，stiffness=1.25 超出 UniVRM 常规 0–1（three-vrm 按原值使用）。摆动层次有限，跳跃/转身时发尾穿领/穿肩风险静态无法排除。处置：候选中把马尾链扩到 3–4 骨并引用头/肩碰撞组，实机测摆动与穿模。

### P2 · 资产卫生与一致性

- **D3 碰撞组死数据（INFO `COLLIDER_UNUSED`）**：12 个碰撞组中 10 个（Spine、UpperChest、Neck、Head、双侧 UpperArm/LowerArm/Hand）已定义但未被任何弹簧骨组引用；仅 Skirt 引用了双腿两组。处置：要么让 Bust/袖/马尾引用它们，要么导出时清理。
- **D4 未引用纹理（INFO `TEX_UNUSED`）**：texture[9] `Shader_NoneBlack`、texture[10] `MatcapWarp_01` 无材质引用（MToon 遗留）。可在导出时移除瘦身。
- **D5 正式文件 meta.title 仍带 “v2 candidate”**：身份元数据与正式资产不一致，不影响加载，建议下次导出改为正式名。

### P3 · 可选优化

- **D6 头发面数占比 64.1%**：低端核显若帧率/内存不达标，优先减头发面或降贴图；当前无 >2048 贴图，无即时风险。
- **D7 无 MToon**：卡通感依赖场景灯光与 unlit/PBR 组合。如需稳定赛璐璐着色，评估经 VRM 插件导出 MToon 的往返成本。

## 5. 兼容性核实（避免误报）

本文件表情 preset 使用 VRM 0.0 草案命名：`a/i/u/e/o/joy/blink_l/blink_r/lookup/lookdown/lookleft/lookright`。已在本项目 `frontend/node_modules/@pixiv/three-vrm/lib/three-vrm.module.js` 第 992–1012 行核实 `v0v1PresetNameMap` 完整覆盖上述命名（a→aa、i→ih、u→ou、e→ee、o→oh、joy→happy、blink_l→blinkLeft、blink_r→blinkRight、lookup→lookUp 等）。检查器按该映射归一化后，**17 个标准 preset 全部覆盖，口型/眨眼 preset 无缺口**；`Surprised` 为 custom（preset=unknown），1 条绑定有效。注意：preset 覆盖齐全仍不等于运行时表情效果已实测。

## 6. 复测指南（任意本地候选）

```powershell
python -X utf8 tools/avatars/inspect_vrm.py <候选.vrm>                          # 单文件基线+缺陷
python -X utf8 tools/avatars/inspect_vrm.py <候选.vrm> frontend/public/models/yui-summer.vrm --diff-geometry   # 几何级对比
python -X utf8 tools/avatars/inspect_vrm.py <候选.vrm> --strict                 # 有 ERROR 退出码 1，可接自动化
python -X utf8 tools/avatars/inspect_vrm.py <候选.vrm> --json                   # 机器可读，含几何/贴图哈希
```

退出码：0 完成；1 `--strict` 且存在 ERROR；2 文件/容器无法解析。检查器同时支持 VRM 0.x 与 VRM 1.0（`VRMC_vrm`/`VRMC_springBone`），已用 `alice-chan-uniform.vrm`（VRM 0.x，23 弹簧组）与 `twist-sample.vrm`（VRM 1.0，sparse accessor）验证通用性；sparse accessor 会跳过数值扫描并聚合提示，结构检查仍执行。

## 7. 未验证项（静态检查边界）

眨眼/眼神/口型/语音朗读的实际效果；VRMA 动作与形象切换；弹簧物理手感与穿模；加载时间、帧率、连续切换内存；脸部拓扑、发束自然度、侧面领口的美术判断；`summer.webp` 缩略图同步。以上需实机与人工验收，本报告不代为声明。

## 8. 本次文件边界

仅新增 `tools/avatars/inspect_vrm.py` 与本文档。未改模型、未改台账（Codex 统一登记）、未安装、未提交、未部署；工作区其他 AI 的并发改动未触碰。中间报告在本机 `.temp/vrm-audit/`，不属于交付物。

> AI生成
