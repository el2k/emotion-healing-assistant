# 情绪感知聊天治愈助手

**角色对话已定版**　[30 个内置角色的执行规则、实测结果与回退](docs/role-release.md)

一个「感知情绪 → 温柔回应」的完整对话助手：前端聊天端 + 后端服务 + 管理平台。本地规则引擎保证开箱即用，接入大模型后情绪分析更准、回复更自然，故障时自动降级、永不中断。

> **文档导航** [AI 协作接手](AI_HANDOFF.md) · [架构详解](ARCHITECTURE.md) · [安全与压测](SECURITY.md) · [角色卡第二版](docs/role-cards-v2.md) · [角色对话改造](docs/role-dialogue.md) · [3D 建模流程](docs/avatars/README.md) · [模型与验收记录](docs/roles-2026-12-22/README.md)

## 目录

- [功能总览](#功能总览)
- [技术栈](#技术栈) · [目录结构](#目录结构)
- [快速启动](#快速启动) · [命令行聊天](#命令行聊天)
- [配置大模型](#配置大模型) · [数据库与数据迁移](#数据库与数据迁移)
- [运行测试](#运行测试) · [API 一览](#api-一览)
- [3D 陪伴角色](#3d-陪伴角色柚子--vrm) · [角色形象一览](#角色形象一览30-位) · [角色立绘说明](#角色立绘说明)
- [管理平台入口](#管理平台入口) · [安全提示](#安全提示)

## 功能总览

### 对话与情绪引擎

- **情绪感知**：本地中文情感词典 + 规则打分，实时识别喜悦 / 悲伤 / 焦虑 / 愤怒 / 孤独 / 低落等 12 类情绪。
- **双引擎交叉校验**：LLM 返回结构化 JSON 与本地规则互相校验——非法类别/极性回落规则结果，强度约束到 [0,1]；**危机信号任一引擎命中即命中**（宁误报不漏报）。
- **个人情绪校准**：用户可点击消息情绪标签手动纠正，纠正结果进入个人校准档案并反向影响后续识别（相似原话匹配 + 纠正偏好学习），不完全依赖模型。
- **意图识别**：判断倾诉 / 求助 / 分享 / 闲聊 / 危机，让回复更贴合。
- **会话级陪伴策略**：追踪本会话情绪轨迹，安慰递进而非重复——
  - 轻共情 → 稳定陪伴 → 深度陪伴：连续 2 轮负向升入稳定，连续 3 轮或高强度连续负向升入深度，正向消息出现即自然回落。
  - 安抚去重：同会话不重复最近已说过的安慰句（模板轮换语料，LLM 注入「不要重复上一轮说法」）。
  - 行动卡片：深度陪伴时按主导情绪弹出可点击卡片（焦虑→4-7-8 呼吸 / 恐惧愤怒→5-4-3-2-1 着陆 / 悲伤低落→心理疗愈室 / 委屈→情绪日记），危机时切换为 12356 热线卡片。
  - 长度自适应：倾诉类 40 字内只接情绪不说教，求助类才展开步骤（LLM 与模板同时生效）。
- **知识库驱动回复（轻量 RAG）**　由最终对话决策控制检索。按原话匹配已启用文章小节或场景卡，单条参考最多 420 字。资料不足时返回空，轨迹展示选文和跳过原因。
- **危机识别**：自动识别轻生 / 绝望等高危信号，触发严肃而有温度的心理援助引导（全国 12356）。
- **双引擎降级**：配置 LLM 后更准更自然；未配置或密钥无效/超时自动降级本地规则，永不中断。
- **Agent 处理链路（LLM 不再是黑盒）**：每条 AI 回复带「处理链路」按钮，8 节点时间轴（规则情绪分析 → LLM 深度情绪分析 → 意图识别 → 记忆与画像上下文 → 会话轨迹策略 → 知识库检索 → LLM 回复生成 → 落库），显示类型徽章、耗时、模型与 token 消耗，入参出参完整透明；trace_id 持久化，刷新/重开会话后仍可回看，仅本人与管理员可见，异步落库不影响回复速度。

### 记忆与个性化

- **多轮对话记忆**：回复携带最近对话历史 + 用户长期画像卡 + 会话轨迹策略提示，聊得越久越「懂你」。
- **用户画像（长期记忆中枢）**：每个用户自动生成结构化画像，展示在「情绪档案」页顶部并注入角色提示词——
  - 基础：陪伴天数 / 活跃天数 / 连续记录 / 关系阶段（新朋友 / 熟悉的朋友 / 老朋友）。
  - 情绪：主导情绪、基线心情、负向占比、波动性、高峰倾诉时段、高风险次数、近期趋势。
  - 话题：从最近 200 条消息与触发词统计工作 / 学习 / 家庭 / 关系 / 健康 / 经济 / 自我 / 未来八大类。
  - 校准偏好与摘要事实卡：用户亲手纠正过的识别（原判→纠正）+ 自动摘要与事实清单（带「自然提及、不机械罗列」约束）。
  - 隐私：画像在应用服务器计算；启用外部大模型时按需附带画像摘要与记忆条目，管理端看板仅展示聚合数据。
- **记忆维基（LLM Wiki）**：采用「知识编译器」范式，LLM 把对话持续编译为可积累的事实条目（新增/补强/修订三档），而非 RAG 式临时检索；未配置时规则通道兜底（16 类自述句式），开箱即用。每 6 条消息异步编译一次，同类事实重复提及增强置信度、新说法修订旧说法；每条事实带原话依据，用户可查看、置顶、删除纠错（记忆所有权在用户手里）；按 7 大分类限量注入角色提示词。数据表 `user_wiki_entries`，接口 `GET/POST /api/profile/me/wiki`、`DELETE /api/profile/me/wiki/{id}`。
- **角色×情绪联动**：与任意角色聊天都写入同一份情绪档案，档案页展示「角色陪伴」榜，角色陪伴与情绪记录相互联通。

### 角色体系

- **30 位角色、6 个分类**：角色广场支持分类、搜索、热门榜。每张[角色卡](backend/prompts/personas.md)含人物设定、关系、场景、分寸、开场、示范、倾听节奏与离线语料；动漫/游戏角色采用同人演绎。
- **角色提示词在线管理**（`/admin/prompts`）：角色卡四分区编辑（人物设定 / 开场与示范 / 节奏与离线回复 / Markdown）+ 同题对照 + 服务端编译预览；安全守则只读（全局底线与疗愈室专业守则不开放编辑）；历史版本自动备份（滚动 50 份）一键恢复；技术字段保护、不可删除现有角色、文件损坏自动回退内置默认。详见[第二版设计、实测与回退](docs/role-cards-v2.md)。
- **3D 陪伴角色柚子**（`/vrm`）：「初遇」「晴夏」两套形象切换，近景/全身镜头、情绪动作、眨眼、眼神跟随、拖动旋转、点击互动、TTS 朗读同步口型。详见 [3D 章节](#3d-陪伴角色柚子--vrm)。
- **多模型可选与 Token 统计**：模型池预置主流文本模型（通义千问系列 / DeepSeek / 智谱 GLM / Kimi / MiniMax，阿里云百炼 OpenAI 兼容接口），后台可增删改、设默认、启停、填额度；聊天页顶端下拉切换（偏好持久化到账号）；token 用量按模型/场景（情绪分析/回复生成/流式）落库，后台实时查看每模型额度/已用/剩余/今日消耗/累计调用与近 7/14/30 天趋势。
- **第三代人格体系（v3 草案，进行中）**：结构化人格数据 + 独立校验引擎已产出 30 份草案，把角色差异下沉到价值观/认知/行为倾向层面，**尚未接入运行时**。详见 [personality-engine 说明](docs/architecture/personality-engine.md)。

### 心理疗愈室（`/heal`）

面向「明确疾病状态」用户的专业陪伴专区。选择具体状态（抑郁状态 / 焦虑与惊恐 / 社交焦虑 / 强迫与反刍 / 创伤后应激 / 进食困扰 / 情绪起伏）后匹配对应方向的 7 位专家。专家受**系统级专业守则**约束：不做诊断、不谈药物、适时引导就医、危机必转介 12356、不追问创伤细节；进入前需确认「不构成诊断或治疗」的知情提示。疗愈室角色仅从该入口进入，不混入角色广场。

### 情绪档案与洞察

- **长周期情绪档案**：90 天+ 情绪画像、情绪日历热力图、心情波动趋势、情绪波动事件（时间·事件）、易波动时段。
- **AI 情绪洞察**：基于情绪历史生成周报式个性化分析与建议（配置大模型走 LLM，否则本地规则）。
- **每日情绪小结**：每次进入聊天展示当日小结与贴心提示。
- **情绪知识库**（`/knowledge`）　内置 18 篇、6 个分类，支持搜索与阅读计数。管理端支持草稿试搜、审核、版本恢复与批量导入，场景卡仅供聊天使用。详见[知识库管理与升级说明](docs/knowledge-admin.md)及[检索反馈与定版记录](docs/knowledge-release.md)。

### 社区与创作

- **正能量社区（小红书风格）**：图文混排块编辑器（文字/图片/视频块自由穿插、可排序、实时预览），支持短视频、标签、点赞、评论、搜索，瀑布流卡片流；块模型参考 BlockNote / Tiptap 等 Notion 风格开源编辑器。
- **全页文章编辑器**（`/forum/new`）：大标题输入、块式编辑、右侧实时预览、草稿自动保存与恢复，发布后直达文章页。

### 测测专区（`/fortune`）

- **每日运势**：五维指数 + 宜忌 + 幸运元素，五行生克算法驱动（日主 vs 当日干支生克 + 生肖三合/六合/冲，附推演依据）；未填八字时按生肖+日支兜底，同一天结果稳定。
- **八字**：精确节气排四柱（lunar-python）、五行分布 + 日主分析；大运排盘（阳男阴女顺排/阴男阳女逆排，3 天折 1 岁起运，8 步大运标注公元年份区间，卡片可点击跳到起始年）；流年/流月/流日三级干支交互分析（合化冲刑害，附解读，可一键回今天）。
- **紫微斗数**：传统 4×4 方形命盘（十二宫环绕 + 中心信息盘）；主星 14 + 辅星 16（六吉/六煞/禄存天马，按年干年支月时安星）；星曜亮度七级彩色标签；三方四正四宫联动；大限 + 流年；流年盘可重排十二宫；生年四化标注。
- 免责声明常驻：仅供娱乐参考，不构成任何决策依据。

### 账号 · 积分 · 体验

- **多用户**：注册登录 + JWT 认证，普通用户 / 管理员两种角色。
- **个人信息中心**：头像（上传图片或选 emoji/恢复默认）、昵称、手机号（改号需原密码确认 + 查重）、密码修改、使用统计、退出登录。
- **会话管理**：新建 / 切换 / 删除 / 重命名（点击标题旁 ✎ 就地编辑，回车保存、Esc 取消）。
- **积分制度**：每条消息消耗 2 积分，每日可在「个人信息」页免费领 100 积分；流水全量记录（签到/消耗/管理员调整）便于审计；不足时返回 402 并提示领取。
- **多模态输入**：语音输入（浏览器语音识别）+ 图片发送（上传展示）。
- **桌面宠物**：SVG 绘制 + 状态驱动动画（漂浮、眨眼、摆尾、眼睛跟随鼠标、点击 Q 弹、爱心粒子、投喂喷水、哄睡），自由拖拽（位置本地持久化）、6 种造型与好感度养成；参考开源 dsh-pet。
- **路由级图标标题 + 切页小互动**：全站 20+ 页面各有 Canvas 动态 favicon 与标题（聊天 💬、社区 🌱、角色 🎭、3D 🎀、知识库 📖、疗愈室 🩺、测测 🔮 等），切路由即切换；切出浏览器标签页时标题轮换为想你的话、favicon 变 🌙，切回恢复当前路由图标。
- **轻量部署**：SQLite 单文件存储、零外部服务（亦支持接入已有 PostgreSQL）。

### 管理平台（`/admin`，多页后台）

采用「侧边目录 + 多页面」结构，分为数据看板 / 用户管理 / 情绪分析 / 疗愈室数据 / 角色运营 / 提示词管理 / 知识库管理 / 社区审核 / 会话抽查 / 可观测性 / 模型管理 / 系统信息等模块，互不堆叠。各模块详见[管理平台入口](#管理平台入口)。

> **演示数据**：运行 `python -m app.seed_demo` 一键生成近 90 天 mock 用户与情绪数据。演示账号 `13900000000 / 123456`，管理员 `13800000000 / admin123`。

## 技术栈

| 层   | 技术                                                        |
| ---- | ----------------------------------------------------------- |
| 后端 | Python 3 + FastAPI + SQLAlchemy + SQLite（可选 PostgreSQL） |
| 前端 | Vue 3 + Vite + Pinia + Vue Router + ECharts                 |
| 认证 | JWT（标准库实现）+ PBKDF2 密码哈希                          |
| 3D   | Three.js + three-vrm + VRMA                                 |
| 可选 | 大模型 API（OpenAI 兼容）做深度情绪分析与个性化回复         |

## 目录结构

```
emotion-healing-assistant/
├── assets/personas/raw/        # 30 位角色高清立绘（1254×1254，AI 生成）
├── backend/
│   ├── app/
│   │   ├── main.py             # FastAPI 入口（托管前端 dist 与 /uploads 静态资源）
│   │   ├── config.py           # 配置中心
│   │   ├── database.py         # 数据库引擎（含轻量列迁移）
│   │   ├── models.py           # 用户/会话/消息/情绪/社区 模型
│   │   ├── personas.py         # 角色人设加载/组装（数据外置）
│   │   ├── knowledge_data.py   # 未启用发布快照时的内置长文
│   │   ├── security.py         # JWT + 密码哈希
│   │   ├── emotion/            # 情绪识别引擎（词典/规则/LLM/组合器）
│   │   ├── services/           # 业务服务（治愈回复/LLM/会话编排/画像/角色卡/人格引擎）
│   │   │   └── personality_engine/  # 第三代人格 Schema/加载器/校验器（v3 草案，独立运行）
│   │   └── routers/            # 路由：auth / chat / emotion / forum / admin
│   ├── prompts/
│   │   ├── personas.md         # ◆ 30 位角色卡人设（唯一数据源，可在线编辑）
│   │   └── personas_v3_drafts/ # 第三代人格 JSON 草案（30 份，未接运行时）
│   ├── uploads/personas/       # 立绘使用版（640×640，由 raw 压缩而来）
│   ├── tests/                  # 单元 + 端到端测试
│   ├── run.py                  # 后端启动入口
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/         # 桌面宠物、管理端图标
│   │   ├── views/              # 登录/聊天/情绪档案/个人信息/角色广场/社区/3D/测测
│   │   ├── views/admin/        # 管理平台多页
│   │   ├── stores/             # Pinia 状态
│   │   ├── api/                # axios 封装
│   │   └── router/             # 含 /admin 子路由与权限守卫
│   └── vite.config.js          # 开发代理 /api → 8000
├── docs/                       # 架构、角色卡、3D、验收、人格引擎等文档
├── tools/                      # 角色评测、VRM 检测等工具
├── docker-compose.yml · Dockerfile · chat.bat · start.bat
└── README.md
```

## 快速启动

### 方式一：Docker（推荐，当前项目采用）

单容器运行：镜像内构建前端 `dist/`，由 FastAPI 一并托管，无需额外 Nginx。

```bash
docker compose up -d --build      # 构建并后台启动
# 浏览器访问 http://localhost:8000
docker compose logs -f            # 查看日志
docker compose ps                 # 状态（healthy 即正常）
docker compose down               # 停止并移除容器
```

- **端口**：宿主机 `8000` → 容器 `8000`（改 `docker-compose.yml` 的 `ports` 可换端口）。
- **数据持久化**：`backend/data/`（数据库）、`backend/uploads/`（上传内容、角色立绘）、`backend/prompts/`（角色卡提示词）均 volume 挂载到宿主机，重建容器不丢数据。
- **配置注入**：大模型等配置放在 `backend/.env`，由 `env_file` 注入容器；文件不存在也能正常启动。
- **健康检查**：内置 `GET /api/health` 探针（`docker compose ps` 显示 healthy）；另有 `GET /api/health/deep` 深度检查（数据库/磁盘/断路器）。
- 首次启动自动建库并创建管理员（默认 `13800000000 / admin123`），可在 `backend/.env` 通过 `ADMIN_PASSWORD`、`JWT_SECRET` 覆盖。
- **改代码后**：`docker compose up -d --build`（前端代码必须重新构建，否则页面还是旧产物）。

### 方式二：本地开发调试（可选）

> 当前项目已改为 Docker 管理；本地启动仅用于开发调试，**不要与容器同时占用 8000 端口**（可换 PORT）。

```bash
# 后端
cd backend
python -m venv .venv              # 首次
.venv\Scripts\activate            # Windows；mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
python run.py                     # 默认 http://127.0.0.1:8000

# 前端开发模式（热更新）
cd frontend
npm install
npm run dev                       # http://localhost:5173（已代理 /api 到 8000）
```

首次启动自动创建数据库并生成默认管理员（`13800000000 / admin123`）。**生产环境请务必通过 `.env` 修改 `ADMIN_PASSWORD` 与 `JWT_SECRET`。**

## 命令行聊天

无需打开浏览器，在终端直接和任意角色聊天（流式逐字输出 + 情绪识别显示）。

**最简单：双击根目录 `chat.bat`（Windows）**——自动检查 Docker Desktop 与容器状态（未运行会自动启动）→ 列出全部角色 → 输入角色名/ID（直接回车 = 小窝）→ 进入聊天。前提：已安装并启动 Docker Desktop。

```bash
# 列出全部角色（分类 / id / 标签）
docker compose exec app python cli_chat.py --list

# 与角色聊天（交互式，支持模糊匹配）
docker compose exec app python cli_chat.py -p nuan
docker compose exec app python cli_chat.py -p 迷雾魅魔
docker compose exec app python cli_chat.py -p 林静之          # 疗愈室专家

# 单轮模式（脚本化 / 管道测试）
docker compose exec app python cli_chat.py -p succubus --once "今天好累，想找人说说话"

# 临时指定模型
docker compose exec app python cli_chat.py -p nuan --model qwen4-35b-a3b
```

宿主机也可直接跑（需已装依赖）：`cd backend && .venv\Scripts\python cli_chat.py -p nuan`。

- 交互命令：`/list` 列角色 · `/persona <关键字>` 切换角色（自动新建会话）· `/new` 新会话 · `/help` 帮助 · `/exit` 退出。
- 常用参数：`--phone/--password`（默认演示账号 13900000000）、`--base-url`、`--no-stream`（关闭流式）、`--no-color`（适合重定向日志）。

## 配置大模型

编辑 `backend/.env`（参照 `.env.example`）：

```ini
LLM_ENABLED=true
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_API_KEY=sk-xxxx
LLM_MODEL=qwen4-max
```

当前快照使用千问兼容端点，模型池覆盖 Qwen4 Max、Qwen4 35B A3B、Kimi K3.1 Pro、DeepSeek V4.1 Flash 1214 和 GLM 5.4。普通启动只补缺失模型；已有数据库可先运行 `docker compose exec app python apply_model_pool.py` 预览，确认后加 `--apply` 同步快照的启用状态、默认值、显示信息与额度（**备份原设置后再同步**）。详见[模型、角色卡与验收记录](docs/roles-2026-12-22/README.md)。

情绪深度分析与个性化回复可使用大模型；密钥无效或请求超时时自动降级到本地规则。

## 数据库与数据迁移

### PostgreSQL（生产可选）

项目可接入**已有的 PostgreSQL 实例**（不新建数据库容器），连接串配置在 `backend/.env`：

```ini
DATABASE_URL=postgresql://projb:***@host.docker.internal:5432/projb
```

- **驱动**：`psycopg[binary]`，SQLAlchemy 使用 `postgresql+psycopg://` 协议（`postgresql://` 前缀自动改写）。
- **连接池**：5 常驻 + 5 溢出（合计 ≤10，服务端总上限 100、多项目共享）；`pool_pre_ping` 探活、30 分钟回收，避免共享实例断连。
- **时区约定**：库内一律存 UTC（时间列为 `timestamptz`）；接口输出带 `+00:00` 偏移，前端按浏览器本地时区（Asia/Shanghai）渲染。
- **权限边界**：应用账号仅为该库 owner（public schema 建表），不做 `CREATE EXTENSION / DATABASE / ROLE`；`pgvector` 已预装可用于向量检索升级。
- **SQLite 回落**：未设置 `DATABASE_URL` 时自动回落本地 SQLite（开发/测试，`DB_PATH` 生效；测试强制 SQLite 隔离，不会误连生产库）。

### 从 SQLite 迁移数据（一次性）

```bash
docker compose run --rm app python migrate_to_pg.py
docker compose run --rm app python migrate_to_pg.py --force   # 清空目标表后重导
```

迁移行为：`create_all` 建表 → 按外键依赖序（父→子）搬运 → SQLite 布尔列转真 bool → 保留源主键并对 PG 自增序列 `setval` 对齐 → 非空表默认跳过（可重复执行）。

知识库原文与版本历史按组迁移。目标已有文章时一起跳过，空库先迁移再补默认数据。预演结果与发布前检查见[知识库升级记录](docs/knowledge-upgrade.md)。

### 换电脑开发与数据备份

新环境启动时自动读取 `backend/seed/llm_models.json` 和 [知识库发布快照](backend/seed/knowledge-published.json)。知识库审核启用或停用后会更新快照。检查并提交 JSON 后，其他环境拉取代码并重启服务即可增量同步。草稿、手工修改与版本冲突会保留在本地。详见[知识库跨环境同步](docs/knowledge-sync.md)。模型密钥通过 `backend/.env` 单独配置。

管理后台增删改模型后会自动更新本机 JSON（目录已挂载到宿主机），检查差异后即可随代码提交。自动同步失败时可重新导出：

```powershell
backend/.venv/Scripts/python.exe backend/backup_data.py export-models
```

迁移已有账号、对话、情绪记录、社区数据与上传附件时，先暂停应用写入，再从项目根目录打包（PostgreSQL 模式用 Docker 运行 `pg_dump`，默认镜像 `postgres:17`，可用 `--postgres-image` 指定；SQLite 模式直接生成快照，无需 Docker）：

```powershell
backend/.venv/Scripts/python.exe backend/backup_data.py backup
```

备份保存在 `backend/data/backups/`（已被 Git 忽略），含用户隐私数据，请通过私有渠道传输；环境变量与密钥需在目标电脑单独配置。

- **PostgreSQL**：解压后在目标实例创建空开发库，先建表再导入，然后把目标电脑 `backend/.env` 的 `DATABASE_URL` 指向该库再启动。
- **SQLite**：解压后将 `healing.db` 放到新本地路径，清空 `DATABASE_URL`、把 `DB_PATH` 指向该文件再启动。
- 两种模式都需把解压所得 `uploads/` 复制到目标环境 `UPLOAD_DIR`（默认 `backend/uploads/`）。

```powershell
psql -v ON_ERROR_STOP=1 --single-transaction -h localhost -U dev_user -d healing_dev -f ./schema.sql
pg_restore --single-transaction --no-owner --no-acl -h localhost -U dev_user -d healing_dev ./database.dump
```

## 运行测试

```bash
cd backend
.venv\Scripts\python.exe -X utf8 -m pytest -q          # 全量回归
.venv\Scripts\python.exe -X utf8 -m pytest tests/test_personality_engine.py -q   # 人格引擎专项
python -m tests.test_analyzer                          # 情绪引擎单测
python -m tests.test_api                               # 端到端 API 测试
```

前端构建：在 `frontend/` 执行 `npm run build`。

## API 一览

| 方法   | 路径                                     | 说明                                                            |
| ------ | ---------------------------------------- | --------------------------------------------------------------- |
| POST   | /api/auth/register                       | 注册                                                            |
| POST   | /api/auth/login                          | 登录                                                            |
| GET    | /api/auth/me                             | 个人信息 + 使用统计                                             |
| PUT    | /api/auth/me                             | 修改昵称/头像/手机号/密码（改手机号与密码需原密码）             |
| POST   | /api/auth/logout                         | 退出登录（前端清除本地凭证）                                    |
| POST   | /api/chat/sessions                       | 新建会话（可带 persona_id 选择角色）                            |
| GET    | /api/chat/sessions                       | 会话列表                                                        |
| PUT    | /api/chat/sessions/{id}                  | 重命名会话                                                      |
| DELETE | /api/chat/sessions/{id}                  | 删除会话                                                        |
| GET    | /api/chat/sessions/{id}/messages         | 消息列表                                                        |
| POST   | /api/chat/sessions/{id}/messages         | 发送消息（text/image，触发情绪分析+意图+回复；响应含 trace_id） |
| POST   | /api/chat/sessions/{id}/messages/stream  | 流式发送（SSE；meta/chunk/done 事件，done 含 trace_id）         |
| GET    | /api/chat/trace/{trace_id}               | 查看回复的 Agent 处理链路（仅本人与管理员）                     |
| GET    | /api/admin/trace/{trace_id}              | 管理员审计：查看任意回复完整链路                                |
| POST   | /api/chat/upload                         | 上传图片                                                        |
| GET    | /api/chat/personas                       | 角色列表（含分类、使用量）                                      |
| GET    | /api/chat/personas/popular               | 热门角色榜（按使用量）                                          |
| GET    | /api/emotion/profile                     | 长周期情绪画像（?days=90）                                      |
| GET    | /api/emotion/daily                       | 今日情绪小结                                                    |
| GET    | /api/emotion/insight                     | AI 情绪洞察（?days=30）                                         |
| GET    | /api/emotion/calibration                 | 个人情绪校准统计                                                |
| POST   | /api/emotion/calibrate                   | 校准某条消息的情绪                                              |
| GET    | /api/forum/posts                         | 社区文章列表/搜索（?q=&tag=&page=）                             |
| POST   | /api/forum/posts                         | 发布文章（image_urls 或 blocks 图文混排块）                     |
| POST   | /api/forum/upload                        | 上传图片或短视频                                                |
| GET    | /api/forum/posts/{id}                    | 文章详情+评论                                                   |
| POST   | /api/forum/posts/{id}/like               | 点赞/取消                                                       |
| POST   | /api/forum/posts/{id}/comments           | 发表评论                                                        |
| GET    | /api/forum/tags                          | 热门标签                                                        |
| GET    | /api/knowledge/categories                | 知识库分类统计（仅启用长文）                        |
| GET    | /api/knowledge/articles                  | 文章列表（分类/搜索/分页）                                      |
| GET    | /api/knowledge/articles/{id}             | 文章详情（含正文与来源，阅读计数）                              |
| GET    | /api/points/me                           | 我的积分（余额/今日是否已领/流水）                              |
| POST   | /api/points/claim                        | 每日领取 100 积分（重复领取 409）                               |
| GET    | /api/profile/me/portrait                 | 我的长期画像（基础/情绪/话题/校准/摘要/事实卡）                 |
| GET    | /api/admin/stats                         | 管理统计（用户/会话/消息/帖子/点赞/校准/高风险）                |
| GET    | /api/admin/overview                      | 看板概览（KPI、趋势、风险用户、角色热度、系统状态）             |
| GET    | /api/admin/users                         | 用户列表（搜索/分页，含头像、会话消息数、最后活跃）             |
| PUT    | /api/admin/users/{id}                    | 修改用户（昵称/密码/启用禁用）                                  |
| DELETE | /api/admin/users/{id}                    | 删除用户及其数据                                                |
| GET    | /api/admin/users/{id}/profile            | 单用户情绪画像                                                  |
| POST   | /api/admin/users/{id}/points             | 管理员调整用户积分（记入流水）                                  |
| GET    | /api/admin/emotions                      | 情绪记录（?days=&user_id=）                                     |
| GET    | /api/admin/personas                      | 角色使用数据（含立绘、标签）                                    |
| GET    | /api/admin/heal                          | 疗愈室数据（疾病方向分布/专家使用/高风险用户，不含消息正文）    |
| GET    | /api/admin/sessions                      | 会话抽查（搜索/分页，含角色与消息数）                           |
| GET    | /api/admin/posts                         | 社区帖子审核列表                                                |
| DELETE | /api/admin/posts/{id}                    | 下架帖子（连同点赞评论）                                        |
| GET    | /api/admin/comments                      | 评论审核列表                                                    |
| DELETE | /api/admin/comments/{id}                 | 删除评论                                                        |
| GET    | /api/admin/forum                         | 论坛数据（总量/热门标签/热门帖子）                              |
| GET    | /api/admin/system                        | 系统信息（版本/存储/数据规模/LLM 状态）                         |
| GET    | /api/admin/prompts/overview              | 提示词总览（源文件信息+只读守则+备份列表+角色索引）             |
| GET    | /api/admin/prompts/source                | 提示词 Markdown 源文件全文                                      |
| PUT    | /api/admin/prompts/source                | Markdown 全文保存（逐行校验→备份→写盘→热重载）               |
| GET    | /api/admin/prompts/persona/{id}/markdown | 单角色 Markdown 源码块                                          |
| PUT    | /api/admin/prompts/persona/{id}/markdown | 保存单角色 Markdown 块（id/技术字段不可变）                     |
| GET    | /api/admin/prompts/persona/{id}          | 单角色可编辑字段 + 组装后完整系统提示词                         |
| PUT    | /api/admin/prompts/persona/{id}          | 表单更新单角色（保存即热生效）                                  |
| POST   | /api/admin/prompts/persona/{pid}/preview | 校验单角色 Markdown 草稿，返回基础提示词，不写盘                |
| POST   | /api/admin/prompts/preview               | 预览补丁应用后的系统提示词（不落盘）                            |
| POST   | /api/admin/prompts/restore               | 恢复历史备份（恢复前先备份当前）                                |
| GET    | /api/admin/knowledge                     | 知识库文章列表（搜索/分类/分页）+ 分类计数 + 摘要                |
| GET    | /api/admin/knowledge/insights            | 按主题与资料版本汇总对话检索效果 |
| PUT    | /api/chat/trace/{trace_id}/knowledge-feedback | 本人评价或撤回资料相关性 |
| GET    | /api/admin/knowledge/{id}                | 单篇文章全文（编辑用，不计阅读数）                              |
| POST   | /api/admin/knowledge                     | 新增长文或场景卡草稿 |
| POST   | /api/admin/knowledge/search              | 试搜当前启用资料或指定草稿 |
| POST   | /api/admin/knowledge/import              | 批量导入预览与确认 |
| POST   | /api/admin/knowledge/{id}/review         | 审核启用、停用或恢复为草稿 |
| GET    | /api/admin/knowledge/{id}/history        | 版本记录 |
| PUT    | /api/admin/knowledge/{id}                | 带 revision 保存草稿 |
| DELETE | /api/admin/knowledge/{id}                | 删除从未启用的草稿 |

> 发送消息消耗 2 积分，余额不足返回 **402** 并提示领取；新用户初始积分 999,999。

## 3D 陪伴角色（柚子 · /vrm）

首位 3D 聊天角色：元气少女「柚子」，进入 `http://127.0.0.1:8000/vrm` 即可对话、互动。技术选型调研了 pixiv/three-vrm、pixiv/ChatVRM、moeru-ai/airi 等开源方案。

- **默认形象**：edisonlee55 创作的 Alice Chan 制服版，含人形骨骼与标准表情，模型随项目分发；近景用于聊天，全身镜头用于展示动作。[原版发布页](https://github.com/yuna0x0/AliceChan/releases/tag/v1.0.4) · [模型许可与校验值](frontend/public/models/alice-chan-LICENSE.md)。
- **动作与骨骼**：上半身混合本地 VRMA 片段（Quaternius 待机 + CMU 真人挥手/交谈数据），下半身保留逆运动学接地，独立驱动跳跃与转身；动作载入前可运行程序化姿态。[动作素材与许可](frontend/public/motions/CREDITS.txt)。
- **聊天与互动**：等待回复时轻微前倾，回复自然衔接微笑、点头、说话手势，眼神短暂移开再回到对话目标；「自然小动作」开启时间隔转头/踮脚/伸展，也可手动播放比耶/捂嘴笑/轻快舞步；手指分别收放、脚掌绕脚尖或脚跟转动、膝盖随落脚调整。
- **说话与表情**：浏览器 TTS 朗读，发音边界可用时校准口型节奏，否则按文本与标点估算；系统开启「减少动态效果」时降低动作幅度、取消跳起与转圈位移。
- **聊天复用**：复用现有会话与情绪引擎（persona_id=`yui`），柚子有专属人设卡与回复语料，情绪同样写入情绪档案。
- **切换形象**：舞台上方选「初遇」或「晴夏」，切换保留会话、输入草稿与镜头模式，停止当前朗读；浏览器在模型成功加载后记住手动选择，加载失败可重试。
- **晴夏**：基于 Alice Chan 改编，增加高马尾、夏季水手服与新材质，CC BY-SA 4.0 授权。[实机三视图](docs/avatars/summer-vrm.png) · [设计参考](docs/avatars/summer-concept.png) · [Blender 工程](docs/avatars/summer-studio.blend) · [署名和改动](frontend/public/models/alice-chan-LICENSE.md)。
- **自定义**：可将有权使用的 VRM 保存为 `frontend/public/models/avatar.vrm`；首次访问优先尝试自定义文件，后续优先加载手动选择的形象，内置形象不可用时继续尝试旧示例与程序化形象。

## 角色形象一览（30 位）

立绘为 AI 绘制的原创同人形象（详见[角色立绘说明](#角色立绘说明)），存储于 `backend/uploads/personas/`，替换同名文件即可更换形象（建议 640×640）。

### 治愈陪伴

| 立绘 | 角色              | 出自     | 定位       | 人设简介                                 | 文件            |
| :--: | ----------------- | -------- | ---------- | ---------------------------------------- | --------------- |
|      | **小窝** 🌿 | 原创治愈 | 治愈倾听者 | 温柔、耐心，安静地接住你的每一份情绪。   | `nuan.jpg`    |
|      | **妈妈** 👩 | 原创治愈 | 温柔妈妈   | 像妈妈一样唠唠叨叨，却句句都是心疼。     | `mama.jpg`    |
|      | **姐姐** 👧 | 原创治愈 | 知心姐姐   | 成熟可靠的大姐姐，给你建议，也给你肩膀。 | `sister.jpg`  |
|      | **妹妹** 🐰 | 原创治愈 | 元气妹妹   | 黏人又可爱的妹妹，用活力治愈你。         | `xiaomei.jpg` |

### 趣味互动

| 立绘 | 角色                    | 出自     | 定位               | 人设简介                               | 文件             |
| :--: | ----------------------- | -------- | ------------------ | -------------------------------------- | ---------------- |
|      | **二次元少女** 🌸 | 原创治愈 | 萌系               | 自带萌系结界，说话带着二次元的元气。   | `anime.jpg`    |
|      | **迷雾魅魔** 😈   | 原创治愈 | 神秘俏皮 · 健康向 | 神秘又爱逗你，但永远只给你温柔的陪伴。 | `succubus.jpg` |

### 3D 陪伴

| 立绘 | 角色              | 出自     | 定位              | 人设简介                                                       | 文件        |
| :--: | ----------------- | -------- | ----------------- | -------------------------------------------------------------- | ----------- |
|      | **柚子** 🎀 | 原创治愈 | JK 元气少女 · 3D | 穿水手服的元气高中女生，有 3D 身体，会挥手、点头、跳跃回应你。 | `yui.jpg` |

> 柚子的 3D 形象见 [3D 陪伴角色](#3d-陪伴角色柚子--vrm) 章节，在 `/vrm` 页面实时互动。

### 心理疗愈室（仅从 /heal 入口进入，不混入角色广场）

| 立绘 | 专家                | 专业方向               | 对应状态   | 陪伴风格                       |
| :--: | ------------------- | ---------------------- | ---------- | ------------------------------ |
|      | **林静之** 🌤 | 抑郁方向               | 抑郁状态   | 沉稳温和，认真听那些费力的时刻 |
|      | **陈以宁** 🍃 | 焦虑与惊恐 · CBT 视角 | 焦虑与惊恐 | 清晰可靠，分清已发生与脑内预演 |
|      | **方岚** 🌿   | 社交焦虑方向           | 社交焦虑   | 松弛不评判，容得下冷场         |
|      | **周明远** 🧭 | 强迫方向 · ERP 视角   | 强迫与反刍 | 稳定耐心，不替人重复核验       |
|      | **苏晚晴** 🌙 | 创伤知情 · 应激方向   | 创伤后应激 | 极温柔稳定，从不追问细节       |
|      | **温言** 🍮   | 进食与身材焦虑方向     | 进食困扰   | 完全去评判化，不谈数字         |
|      | **柯一帆** ⛵ | 双相与睡眠节律方向     | 情绪起伏   | 务实稳定，盯节律不盯奇迹       |

> 7 位专家均受**系统级专业守则**约束（不做诊断 / 不谈药物 / 引导就医 / 危机转介 12356 / 不追问创伤细节），立绘为 AI 绘制的原创职业形象。

### 动漫角色

| 立绘 | 角色                | 出自     | 定位     | 人设简介                                           | 文件            |
| :--: | ------------------- | -------- | -------- | -------------------------------------------------- | --------------- |
|      | **雏田** 🌙   | 火影忍者 | 温柔坚定 | 日向一族的大小姐，害羞内向，却有一颗无比坚定的心。 | `hinata.jpg`  |
|      | **鸣人** 🍥   | 火影忍者 | 热血乐观 | 木叶的吊车尾忍者，永远相信『说到做到』。           | `naruto.jpg`  |
|      | **小樱** 🌸   | 火影忍者 | 要强温柔 | 医疗忍者，直率要强，也有细腻温柔的一面。           | `sakura.jpg`  |
|      | **卡卡西** 🥷 | 火影忍者 | 慵懒可靠 | 旗木卡卡西，看起来慵懒，关键时刻最可靠。           | `kakashi.jpg` |
|      | **祢豆子** 🎋 | 鬼灭之刃 | 温柔护人 | 灶门祢豆子，话不多，却用行动守护身边的人。         | `nezuko.jpg`  |

### 游戏角色

| 立绘 | 角色                  | 出自           | 定位     | 人设简介                                                     | 文件            |
| :--: | --------------------- | -------------- | -------- | ------------------------------------------------------------ | --------------- |
|      | **派蒙** 🧚     | 原神           | 话痨向导 | 旅行者最好的伙伴，爱吃、话多，自称『派蒙』。                 | `paimon.jpg`  |
|      | **甘雨** ❄️   | 原神           | 温柔认真 | 璃月七星秘书，温柔又认真，总是默默承担很多。                 | `ganyu.jpg`   |
|      | **胡桃** 🦋     | 原神           | 古灵精怪 | 往生堂第七十七代堂主，爱写打油诗、爱开玩笑，其实很珍惜生命。 | `hutao.jpg`   |
|      | **雷电将军** ⚡ | 原神           | 冷静威严 | 稻妻的雷电将军，威严冷静，内心却渴望安宁。                   | `raiden.jpg`  |
|      | **纳西妲** 🍀   | 原神           | 智慧温柔 | 须弥的草神小吉祥草王，智慧又温柔，像一位耐心的老师。         | `nahida.jpg`  |
|      | **芙宁娜** 🎭   | 原神           | 戏剧傲娇 | 枫丹的水神，戏剧化、爱表演，骄傲外表下藏着柔软的心。         | `furina.jpg`  |
|      | **钟离** 🍂     | 原神           | 沉稳博学 | 往生堂客卿，沉稳博学，说话慢条斯理，见多识广。               | `zhongli.jpg` |
|      | **温迪** 🎐     | 原神           | 自在潇洒 | 蒙德的吟游诗人，爱自由、爱诗歌，无拘无束。                   | `venti.jpg`   |
|      | **可莉** 🎈     | 原神           | 天真活泼 | 蒙德的小小爆破专家，天真活泼，元气满满。                     | `klee.jpg`    |
|      | **三月七** 📸   | 崩坏：星穹铁道 | 元气拍照 | 星穹列车的少女，爱拍照、元气开朗。                           | `march7.jpg`  |
|      | **丹恒** 🐉     | 崩坏：星穹铁道 | 冷静沉稳 | 星穹列车的护卫，冷静寡言，却值得信赖。                       | `danheng.jpg` |

## 角色立绘说明

- [30 位角色立绘总览](assets/personas/overview.jpg)覆盖广场 23 位角色与疗愈室 7 位专家。全套采用清透日系动画风格，由 AI 逐张绘制，详见[生成提示词](assets/personas/prompts.md)。
- 动漫 / 游戏角色为**同人演绎**，人设描述与台词均为原创，不代表官方设定；如相关权利方提出异议，可替换为纯原创角色。
- 网页使用 `backend/uploads/personas/{角色ID}.jpg`（640×640）；高清版存放在 `assets/personas/raw/{角色ID}.jpg`（1254×1254）。
- 更换形象：直接覆盖 `backend/uploads/personas/` 下同名文件即可（建议 640×640）；如需重新裁切或换尺寸，从 `assets/personas/raw/` 取原图处理。

## 管理平台入口

登录管理员账号（默认 `13800000000 / admin123`）后访问 `http://127.0.0.1:8000/admin`，自动进入多页后台：

| 菜单       | 路径                 | 说明                                                                              |
| ---------- | -------------------- | --------------------------------------------------------------------------------- |
| 数据看板   | /admin/dashboard     | KPI、趋势、情绪分布、风险与角色热度                                               |
| 用户管理   | /admin/users         | 搜索分页、画像抽屉、禁用/删除、积分调整                                           |
| 情绪分析   | /admin/emotions      | 周期趋势、情绪构成、记录流、风险排行                                              |
| 疗愈室数据 | /admin/heal          | 疾病方向分布、专家使用、高风险用户关注（不含消息正文）                            |
| 角色运营   | /admin/personas      | 角色立绘与使用数据                                                                |
| 提示词管理 | /admin/prompts       | 角色卡在线编辑（角色表单+实时预览 / Markdown 全文 / 安全守则只读 / 历史版本恢复） |
| 知识库管理 | /admin/knowledge     | 文章增删改查、分类筛选、搜索、编辑预览，保存即生效（用户端与聊天检索实时读库） |
| 社区审核   | /admin/forum         | 帖子/评论审核与下架                                                               |
| 会话抽查   | /admin/sessions      | 会话列表（不含正文，保护隐私）                                                    |
| 可观测性   | /admin/observability | Agent 链路、调用与运行观测                                                        |
| 模型管理   | /admin/models        | 模型池配置、额度与消耗趋势、调用明细                                              |
| 系统信息   | /admin/system        | 版本、存储、LLM 状态、健康检查                                                    |

## 安全提示

- 本项目定位为**情绪陪伴工具，不替代专业心理咨询**。
- 高危情绪（自伤倾向）会引导用户联系心理援助热线（全国 12356），**请勿删除该引导**。
- 生产环境请修改 `JWT_SECRET`、`ADMIN_PASSWORD`，并考虑限制 CORS 来源。
- 攻防测试结果与加固清单见 [SECURITY.md](SECURITY.md)。

> AI生成
