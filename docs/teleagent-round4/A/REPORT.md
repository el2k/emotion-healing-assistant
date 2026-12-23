# 任务 A · 人格差异化候选稿 · 交付报告

日期：2026-12-23。会话：TeleAgent 协作会话（任务 A）。唯一写入目录：`docs/teleagent-round4/A/`。

## 0. 边界与合规

- 只读 `AI_HANDOFF.md`、`docs/architecture/dialogue-engine-v3.md`、`personas.md`、`personality_engine`、`dialogue_engine`、`role_card`、`chat_service`、`demonstration_service`、`dialog_flow`、`llm_reply` 及原 30 张 v3 卡；运行 `git status --short` 区分已有改动。
- 未修改任何其他文件、`AI_WORKLOG.md`、现有角色卡、应用代码、环境配置或数据库；未执行 git 提交/还原/清理/推送/Docker。原 `backend/prompts/personas_v3_drafts/` 未被覆盖（git status 仅显示 `A/` 为新增）。
- 使用 `backend\.venv\Scripts\python.exe -X utf8`。素材均为虚构中文；未读取密钥或真实用户聊天，未外发数据，未调用收费接口。
- **所有前后对照均为创作样例，不是模型实测。** 本轮未调用任何模型。
- 未读取 C 目录题目（`C-blind-eval.txt`）。

## 1. 文件清单

| 文件 | 说明 |
| --- | --- |
| `A/cards/nuan.json` | 小窝候选卡（副本精修） |
| `A/cards/yui.json` | 柚子候选卡 |
| `A/cards/mama.json` | 妈妈候选卡 |
| `A/cards/sister.json` | 姐姐候选卡 |
| `A/cards/hinata.json` | 雏田候选卡 |
| `A/cards/zhongli.json` | 钟离候选卡 |
| `A/FIELD_AUDIT.md` | 字段消费核对：哪些 v3 字段真实参与生成（含行号与路径约束） |
| `A/COMPARISON.md` | 六人对照表、最易混淆三对及差别、剩余 24 张相似风险建议 |
| `A/SAMPLES.md` | 四场景×六人前后对照创作样例（含权限/篇幅约束说明） |
| `A/validate.py` | 内存替换 30 张集合校验器（只读原目录） |
| `A/validation_result.json` | validate.py 实际运行结果 |
| `A/REPORT.md` | 本报告 |

中间脚本（`.temp/round4a_build.py`、`.temp/round4a_dump.py`）为过程文件，不属于交付。

## 2. 复现命令（仓库根目录 PowerShell）

```powershell
# 校验：内存替换六张候选进原 30 张集合，调用现有 validate_personality / validate_all
backend\.venv\Scripts\python.exe -X utf8 docs\teleagent-round4\A\validate.py
```

如需重建候选副本（过程脚本，只读原卡、只写 A/cards）：
```powershell
backend\.venv\Scripts\python.exe -X utf8 .temp\round4a_build.py
```

## 3. 实际结果

`validate.py` 运行（退出码 0）：
- 六张候选逐张 `validate_personality` 通过；保留性核对（身份/边界/护栏/示范ID/情境/行为/persona_id）全部 OK。
- 替换后全库 `validate_all`：**ok=True，count=30，examples_total=180，errors=[]，warnings=[]**。ID 全覆盖、跨角色台词与认知签名无逐字重复、示范总量达标。
- 六人 `choose_move` 基础分排序（实测）：
  - nuan：reflect 0.97 ＞ space 0.74 ＞ notice 0.70 ＞ connect 0.40 ＞ side 0.23
  - yui：side 0.94 ＞ notice 0.79 ＞ connect 0.56 ＞ reflect 0.51 ＞ space 0.24
  - mama：notice 0.91 ＞ side 0.60 ＞ reflect 0.56 ＞ connect 0.53 ＞ space 0.15
  - sister：notice 0.86 ≈ side 0.85 ＞ connect 0.75 ＞ reflect 0.56 ＞ space 0.25
  - hinata：notice 0.86 ≈ reflect 0.82 ＞ space 0.58 ＞ connect 0.44 ＞ side 0.32
  - zhongli：connect 0.91 ＞ notice 0.77 ＞ reflect 0.71 ＞ side 0.60 ＞ space 0.59
- 形成 4 种明显领先（reflect/side/notice/connect）＋2 种接近双高（姐姐 notice/side、雏田 notice/reflect），同一输入下动作选择已拉开。

主要精修内容（详见各卡与 COMPARISON/SAMPLES）：
- 优先改运行时消费字段：first_attention、rhythm、silence_style、vocabulary、mistake_admission、user_good_news、relationship 四阶段、5 个 choose_move 权重＋相关 traits；示范按情境/行为保留 ID 仅改台词。
- 清理问题：柚子 reject 示范原抓「又」字（与小窝认知签名串味）改为自己的第一反应；柚子/妈妈/钟离 relationship.familiar 原「记得你爱吃什么/记得你的取舍」属虚构用户事实，改为「你主动说过才接」；妈妈/姐姐/柚子多处把庆祝或关心写成命令（「今晚就去吃顿好的」「别让他们连你一起评审」「别让杂事堆回来」）改为非指令表达；钟离 unfair 原用「这笔账记在他名下」与姐姐责任账串味，改为名实/承诺辨析；雏田「我好像懂一点」重复使用已错开；柚子 correction「下次破万我再加倍喊」属未来承诺，改为「这份高兴不打折」；钟离 goodnews「长久等待终有回音」、姐姐 goodnews「你认真准备的那一场」属虚构用户事实，已删。
- 拒绝建议处（reject_advice 示范与场景四①②）逐条核对：无 `_policy_violation` 建议/追问标记，未用隐性建议或反问替代。
- 权重为「明显领先/接近双高」两种形态，未机械调极值。

## 4. 剩余问题与已知边界

1. **代写与 quiet 路径不消费 v3 字段**（FIELD_AUDIT 第 2/3 节）：one_sentence 与 move=quiet 走固定文案，候选稿无法直接改变这两条路径口吻；其差异化来自 personas.md voice 与系统提示词。场景四③仅为约束示意，需盲评单独观察。
2. **v3 示范是兜底**：示范主源是 `demonstration_service`（personas.md examples＋离线语料），v3 dialogue_examples 仅在主源为空且未命中 masked/focus_shift/one_sentence/space/quiet/other 主体时回退注入。候选示范的实际命中率需在盲评中统计。
3. **篇幅上限**：listen/celebrate 实际≤45 字，zhongli 的 sentence_length=long 不被 length_hint 读取；其「舒缓辨析」必须在短句内成立，候选 rhythm 已按此约束撰写，但是否自然需实测。
4. **enrich 460 字截断**：消费字段过长会丢失辨识度；候选已尽量精简，仍建议在盲评中核对截断后保留的字段。
5. **校验器只查逐字重复**：近似模板/共享套话不被拦。剩余 24 张存在「笑是否勉强」「硬撑/疲惫」「被忽略/委屈」及 heal_* 临床簇等近似风险（COMPARISON 第三节），仅给建议，未改文件。建议后续增加关键词重叠预警与权重领先形态错开。
6. **未做模型盲评**：本轮为候选稿与静态校验，主观辨识度改善需由后续「固定模型、隐藏角色名、6 角色×8 场景×3 轮」独立盲评验证；现有结果不能证明线上体验改善。
7. 候选稿未部署、未接聊天流程；是否替换原卡由 Codex 审阅后决定。回退方式：删除 `A/cards/` 即回到原 30 张（原目录从未被改动）。

## 5. 下一步建议

- 由 Codex 审阅 FIELD_AUDIT 与候选卡，决定是否将六张候选并入原目录（需重启进程刷新缓存）。
- 组织隐藏角色名的独立盲评，优先记录主体归属、是否接住最新焦点、拒绝后的执行、无依据新增事实，再评自然度与角色区分度；重点核对小窝×雏田、妈妈×姐姐、柚子×姐姐三对，以及代写/quiet 路径。
- 视盲评结果再处理剩余 24 张的近似簇与权重领先形态。

> AI生成
