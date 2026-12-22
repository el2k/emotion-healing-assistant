# 3D 形象交接 · 晴夏

## 当前正式版本 2.1 · 2026-12-22

在 [2.0 备份](candidates/yui-summer-v2.vrm) 上比较效果。2.1 重新制作了折叠领结和飘带，校正背领双白线遮挡、刘海层次和发丝高光。复核发现原马尾已有 6 个节点，原检测脚本只数了根。现已修正递归计数及 VRM 0.x 的视线检测。新资产调整了发尾权重、阻尼和刚度，接入上胸、颈、头以及双侧上臂共 5 组碰撞体。

从项目根目录运行 `& .\.temp\blender-4.5.3-windows-x64\blender.exe --background --factory-startup --python-exit-code 1 --python tools/avatars/rebuild_summer_v2.py -- --atelier`，产物在 `.temp/avatars/yui-summer-v2.1.vrm`。正式 [VRM](../../frontend/public/models/yui-summer.vrm) 的 SHA-256 为 `39d2d1a5c778318209eb1f402da4306c3a4c1d8be82140d4ce12ead4b848b0fe`。本机 8000 端口返回的文件已逐字节比对。

[近景](candidates/atelier-closeup.png) · [正面](candidates/atelier-full.png) · [侧面](candidates/atelier-side.png) · [背面](candidates/atelier-back.png) · [挥手](candidates/atelier-wave.png) · [拍手](candidates/atelier-clap.png)

[Blender 2.1 编辑副本](candidates/summer-v2.1.blend) 经 Blender 4.5.3 重新打开，含 192 根骨骼、57 个面部形态键和 11 张打包图像。使用通用 glTF 导入，未安装 VRM 扩展，专用数据以 VRM 和生成脚本为准。脚本不会读取手工修改的场景。模型和编辑副本沿用 edisonlee55 的 Alice Chan 署名与 CC BY-SA 4.0。

隔离页面加载 13,335,572 字节的 2.1，检查了正侧背、近景、挥手、拍手、跳跃、转圈、切换、草稿和刷新。静态检查 0 错误、0 警告、6 条信息，仍含闲置纹理、碰撞组和未配置碰撞的其他弹簧组。未验收语音驱动、全部姿态穿模、实体手机性能或专业美术品质。缩略图沿用既有版本。回退时将 2.0 备份复制到 `frontend/public/models/yui-summer.vrm`，重建 app 后复测。下文早期版本记录仅供追溯。

**目标**　让同一份 VRM 在网页近景、全身和动作中都接近设定。验收时先看网页。当前主要差距在表情、头发分束、服装和光影，先保留现有 Vue、Three.js、three-vrm 和 VRMA。只有在同一资产能在别的查看器正常显示、项目中仍复现具体缺陷时，才针对加载、材质或动作模块排查。

[返回 AI 接手入口](../../AI_HANDOFF.md) · [角色与模型许可](../../frontend/public/models/alice-chan-LICENSE.md)

## 在这台电脑开始

- 项目根目录为 `C:\Users\hmx\Desktop\emotion-healing-assistant`。
- Blender 4.5.3 LTS 是 Windows x64 便携版，位置为 `C:\Users\hmx\Desktop\emotion-healing-assistant\.temp\blender-4.5.3-windows-x64\blender.exe`。完整目录包含运行库和 Python。搬迁时保留整个文件夹。
- `.temp/` 被 Git 忽略。若清理临时目录或换机，[从 Blender 官方目录下载](https://download.blender.org/release/Blender4.5/) `blender-4.5.3-windows-x64.zip`，用同目录的 `blender-4.5.3.sha256` 核验后解压。也可以将下方 `$blender` 改为其他已验证的路径。
- 对其他 AI 而言，能读取代码并运行本机 PowerShell 就能使用后台模式。有图形界面的 AI 才需要实际操作 Blender 窗口。云端 AI 无权访问本机时，交给它模型、源文件、图片与脚本，单独贴路径无法传递文件。

```powershell
Set-Location -LiteralPath 'C:\Users\hmx\Desktop\emotion-healing-assistant'
$blender = (Resolve-Path '.\.temp\blender-4.5.3-windows-x64\blender.exe').Path
$scene = (Resolve-Path '.\docs\avatars\summer-studio.blend').Path
& $blender --version
& $blender --background --disable-autoexec $scene --python-exit-code 1 --python .\tools\avatars\inspect_scene.py
```

[只读检查](../../tools/avatars/inspect_scene.py) 已在本机验证。当前网格 Face、Body、Hair 共用 192 根骨骼，Face 有 57 个不含 Basis 的形态键，工程内嵌 11 张图片。还有一个无骨骼的 Icosphere，导出前检查用途，只选择角色相关对象。以上数量供比对，新角色不必与晴夏一致。打开窗口时运行 `& $blender --disable-autoexec $scene`，修改前另存为候选版本。

## 软件怎么选

| 要做的事 | 建议 | 判断是否就绪 |
| --- | --- | --- |
| 查看、雕刻、修改网格、做材质、运行现有生成脚本 | 本机 Blender 已够用 | 上面的检查成功。无需另装系统 Python 来跑 Blender 脚本 |
| 手工修改后往返导入、导出 VRM | 优先补 [VRM format 扩展](https://extensions.blender.org/add-ons/vrm/)，查看[作者安装说明和自动化接口](https://github.com/saturday06/VRM-Addon-for-Blender) | 本次检查导入和导出均为 false。安装启用后重启，复跑检查应均为 true，再做一次无改动往返测试 |
| 新建完全不同的日系人物底模 | 可选 [VRoid Studio](https://vroid.com/en/studio)，保留 .vroid 源工程，再导出候选 VRM | 需要新脸型、发型、服装时再用。当前没有晴夏的 .vroid 工程 |
| 布料绘制、烘焙和材质精修 | 先用 Blender，团队已有专业贴图工具时可接入 | 浏览器实机能看到细节后再决定是否增加付费软件 |
| 新动作 | 现有 `frontend/public/motions/` 和 VRMA 播放层先复用 | 仅缺动作片段时补内容，暂不引入 Unity 或 Unreal |

推荐在 Blender 的 Edit → Preferences → Get Extensions 搜索 `VRM format`，核对作者 saturday06、版本兼容性后启用。离线时从扩展页下载匹配的包，用 Install from Disk 安装。本次仅确认环境，未安装扩展。检查已启用的用户扩展时不要加 `--factory-startup`。

## 哪个文件才是起点

| 文件 | 作用 |
| --- | --- |
| [设定三视图](summer-concept.png) | 美术目标，包含深棕高马尾、轻薄刘海、琥珀眼、短袖水手服、双线藏青领、红领结、百褶裙、白短袜和深色乐福鞋。保持健康、自然的动漫表现 |
| [模型三视图](summer-vrm.png) · [网页近景](summer-stage.png) | 本轮改动前的对照。不要拿生成的设定图替代运行截图 |
| [实际 VRM](../../frontend/public/models/yui-summer.vrm) | 线上加载格式，VRM 0.x。做人形骨骼、表情、弹簧骨和材质往返时从这里开始 |
| [Blender 场景](summer-studio.blend) | 用普通 glTF 导入建立的编辑副本，带几何、骨架、形态键、灯光和相机。不能据此推断 VRM 专有元数据还在 |
| [生成脚本](../../tools/avatars/rebuild_summer.py) | 从固定版本 Alice Chan 构造晴夏的网格、材质、骨骼和顶点遮蔽。原网格索引写在代码中，只适用于这份源文件 |

**路径 A · 复现和程序化修改**　已有脚本不需要 VRM 插件。下列命令只写 `.temp/avatars/yui-summer-rebuilt.vrm`，再次运行会覆盖这个临时产物。它不会读取或覆盖手工修改的 .blend。

```powershell
& $blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python .\tools\avatars\rebuild_summer.py
if ($LASTEXITCODE -ne 0) { throw '模型重建失败' }
(Get-FileHash '.\.temp\avatars\yui-summer-rebuilt.vrm').Hash
(Get-FileHash '.\frontend\public\models\yui-summer.vrm').Hash
```

本机原版重建实测两者一致，SHA-256 为 `80c2dfa0408cc3638dcf02fc0403042a6751d63a50b928a2a7d65d5f9046583c`。改造后文件哈希自然会变化。生成器使用原模型授权的改编路径，署名和 CC BY-SA 4.0 信息随派生资产保留。

**路径 B · 手工精修**　建议优先采用。用扩展把实际 VRM 导入新场景，保持原格式导出一次到候选文件。比对朝向、比例、MToon 和 PBR、透明层、口型、眨眼、头发摆动和手势。若失败，先排查哪些绑定或材质丢失。通过后另存 `summer-v2.blend`，按下节精修。若沿用现有 .blend 的网格，先核对骨架和形态键，再在 VRM 工程里转移改动。导出前检查 humanoid、表情、lookAt、spring bones、第一人称设置和授权。只改 .glb 后缀不会产生这些数据。

**路径 C · 采用外部优质模型**　先记录作者、来源、版本、可否修改、网页随包分发、商业使用范围与署名条件。若作者只允许展示或禁止再分发，不放进 public。候选先按同机位和同动作对比。换了新底模就单独保留其许可与源文件，页面署名随实际加载文件切换。

## 建模迭代次序

1. **近景脸部**。先固定中性表情、笑、闭眼和说话四个状态。对比下颌轮廓、眉眼距离、瞳孔高光、嘴角和面部阴影。调整拓扑前备份形态键，避免后续眨眼或口型失效。
2. **头发**。先调高马尾的轮廓与扎点，再分大束、碎发和细高光。检查侧面、背面、快速转头和跳跃，避免发束像等宽圆管、发尾穿领或弹簧失控。
3. **服饰**。贴合肩领和后领，检查蝴蝶结厚度、袖口、腰线、裙褶和鞋袜边缘。对照放松、抬臂、拍手、转身的腋下与手腕。只把能在网页保留的褶皱、纹理和遮蔽算进成果。
4. **打光和性能**。保持基线镜头和灯光各出一套新旧对照，另做打光试验。分别记录 VRM 大小、同一设备加载到可操作时间、转身帧率和连续切换后的内存变化。首版约 13.0 MB，作为参考。先定位瓶颈，再减面或降贴图规格。

## v2 程序化候选（2026-12-22）

- 候选文件：[candidates/yui-summer-v2.vrm](candidates/yui-summer-v2.vrm)
- SHA-256：`7e7b83e98d92ad77ba74fe01bb9d19dfcbafd4ff7494614fb58b4c2a2301d6dc`
- 大小：13,244,420 字节。覆盖前正式 `frontend/public/models/yui-summer.vrm` 为 `80c2dfa0408cc3638dcf02fc0403042a6751d63a50b928a2a7d65d5f9046583c`；用户确认后已用候选覆盖正式文件，原版备份为 [backups/yui-summer-formal-80c2dfa0.vrm](backups/yui-summer-formal-80c2dfa0.vrm)。

生成脚本：[tools/avatars/rebuild_summer_v2.py](../../tools/avatars/rebuild_summer_v2.py)。它仍从固定哈希的 Alice Chan 授权底模程序化重建，不读取手工 `.blend`，不安装 VRM 扩展。

本次程序化改造：

- 脸部：在保留 57 个形态键的前提下，轻微收紧下颌、调整嘴角和脸颊遮蔽。
- 头发：马尾主束从 19 增至 22，加入根/中/尾半径变化与更多细碎发；发丝高光增强，粗糙度降低。
- 服装：后领抬高，领结加厚，裙褶阴影加深。
- 材质：头发高光更明显，保留琥珀眼、棉布纹理和顶点遮蔽烘焙。

结构校验：候选与正式版均为 196 节点、2 套 skin、192 关节、57 个面部形态键、5 组弹簧骨、54 根 humanoid 骨骼、13 材质、14 图片。候选缓冲略增，主要来自发束几何。

网页试装：通过临时路由拦截 `avatar.vrm` 加载候选，未把候选写入正式 public 模型目录。已生成 [candidates/](candidates/) 下正式/候选近景、全身、挥手、拍手、跳跃、转身和切换后截图。候选版拍手、跳跃、转身、切回晴夏再切回候选均通过，草稿保留，页面脚本错误 0；调试显示 18 个表情、左右各 15 根手指骨、idle/talk/wave 动作资源。

视觉复核：近景未见面部崩坏、眼睛/嘴缺失、头发黑块或领口严重错位；全身未见四肢缺失、穿肩/穿领、裙装破面或鞋袜异常。该结论是严重可用性检查，不等于美术精修最终通过。

仍未验收：

- 标准正/侧/背三视图未单独导出；当前主要是网页同机位近景/全身和动作截图。
- 眨眼、眼神、口型、语音朗读未逐项实测。
- 加载到可操作时间、转身帧率、连续切换内存未测。
- 脸部拓扑、发束自然度和侧面领口仍需人工美术判断；程序化候选不能替代手工精修。
- 候选已按用户确认覆盖正式 `yui-summer.vrm`；`builtInLooks` 文件名未变，晴夏入口现在加载 v2 内容。缩略图 `summer.webp` 未同步更新。

正式覆盖复测：重建验收产物后，网络请求确认 `yui-summer.vrm` 返回 13,244,420 字节；晴夏入口、近景/全身、挥手/拍手/跳跃/转身、切到初遇再切回、刷新后选中态和草稿保留均通过，页面脚本错误 0。覆盖后截图见 `candidates/formal-v2-*.png`。

回退：原版备份哈希已复核。需要回退时执行：

```powershell
Copy-Item -LiteralPath '.\docs\avatars\backups\yui-summer-formal-80c2dfa0.vrm' -Destination '.\frontend\public\models\yui-summer.vrm' -Force
Get-FileHash '.\frontend\public\models\yui-summer.vrm'
```

回退后应重新构建/刷新页面，并复测晴夏与初遇两套形象。候选目录可继续保留用于迭代。

## 网页接入和验收

- [VrmChat.vue](../../frontend/src/views/VrmChat.vue) 管理列表、加载顺序、缩略图、署名和 `eh_vrm_model`。新增形象要同步检查 `builtInLooks`、已保存文件名白名单、`onModelReady` 和署名条件。新增多套时建议从同一份配置派生，避免刷新后丢选择。
- [VrmGirl.vue](../../frontend/src/components/VrmGirl.vue) 负责加载、镜头、光照、表情、语音和资源释放。[vrmRig.js](../../frontend/src/components/vrmRig.js) 管骨骼与手指，[vrmMotion.js](../../frontend/src/components/vrmMotion.js) 管本地动作，[vrmPerformance.js](../../frontend/src/components/vrmPerformance.js) 管 VRMA。初遇和晴夏同属 `yui`，单纯换衣不创建会话。
- 临时试装可以用 `frontend/public/models/avatar.vrm`。先检查该文件是否已被占用，已有自定义模型时另用唯一候选名和临时配置。测试结束不要把临时试装文件混进正式构建。

```powershell
Push-Location .\frontend
try {
    npm run build
    if ($LASTEXITCODE -ne 0) { throw '前端构建失败' }
    npm run dev -- --host 127.0.0.1
} finally { Pop-Location }
```

新工作区缺依赖时在 frontend 先运行 `npm ci`。按终端实际端口打开 `/vrm`，使用测试账号或拦截 API 的隔离测试页面。若使用真实后端，按[项目启动说明](../../README.md)启动。控制台 `window.__vrmDebug?.()` 能查看模式、表情、指骨和动作资源。还要通过 Network 请求、页面选中态和实际外观确认加载的是候选文件，防止回退模型被误判为成功。

- [ ] 导出正、侧、背全身图及手机和桌面实机近景。原图、旧版、新版分别标明，机位一致。
- [ ] 测试眨眼、眼神、口型、挥手、拍手、转身、跳跃、旋转和点击。语音未实测则明确记录。
- [ ] 切换形象后会话、草稿和镜头保留，刷新记住已成功加载的选择。快速连点、坏文件、404、重试和卸载都要检查。
- [ ] 提交源工程、VRM、缩略图、署名、测试结果及已知差距。保留原文件或可还原版本；若新模型失败，把列表和署名切回旧版本，复测两套原形象。

> AI生成
