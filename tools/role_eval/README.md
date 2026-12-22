# 角色卡 B：独立双盲评测工具

本目录只提供离线材料与标准库 CLI，不连接应用、不调用真实 LLM，也不自动判断回复质量。

- `holdout.json`：20 组全新中文三轮留出场景，只含用户话与评审关注点，不含参考答案。
- `blind.py`：将两份回复对齐、匿名并逐组随机互换 A/B；人工填写后再用独立密钥解盲计分。
- 运行要求：Python 3.8+，仅使用标准库，无需安装依赖。

## 1. 准备两份回复

两个文件都必须是等长的 JSON 数组。每一项格式如下，`replies[i]` 对应该组 `turns[i]` 的回复：

```json
[
  {
    "id": "h01",
    "persona_id": "yui",
    "turns": ["用户第一句", "用户第二句", "用户第三句"],
    "replies": ["回复第一句", "回复第二句", "回复第三句"]
  }
]
```

约束：

1. 两边按相同 `id` 配对，输入顺序可以不同；同一文件内 `id` 不得重复。配对时分别保留两侧的 `persona_id` 供计分解盲，因此两侧角色可以不同（如 `yui` 与 `nuan`），也可相同（用于同角色版本对照）。
2. 同一 `id` 的 `turns` 必须逐字一致，每边 `replies` 数量必须等于 `turns` 数量。
3. 回复允许是空字符串，便于记录无响应；用户话不能为空。
4. 输入中的额外字段不会复制到人工评选表。

## 2. 生成匿名人工评选表

在项目根目录执行。PowerShell 示例：

```powershell
python -X utf8 tools/role_eval/blind.py pack `
  --left .temp/role-eval/yui.json `
  --right .temp/role-eval/nuan.json `
  --name yui=柚子 `
  --name nuan=小窝 `
  --sheet .temp/role-eval/review.json `
  --key .temp/role-eval/private-key.json
```

- 每组独立随机决定 A/B 是否互换，组数相同时也不保证两边各有多少次 A。
- 评选表不含 `persona_id` 或输入来源，只保留中性的 `row_id`、`id`、`turns`、`A`、`B`、`vote`、`notes`。
- `persona_id` 会自动从用户话和回复中遮罩。请用重复的 `--name` 传入每个角色的实际显示名及可能别名；工具无法猜测未提供的别名。所有已知名称统一替换为 `【角色】`，ASCII 名称不区分大小写。
- **只把 `review.json` 交给评审。`private-key.json` 是逐行 A/B 到输入来源和角色的解盲映射，必须单独保管。**
- 输出文件采用独占创建，已有同名文件会报错而不会覆盖。重新打包时请使用新文件名，并保留旧密钥与旧评选表的对应关系。

评选表中的一行结构如下，A/B 数组与 `turns` 按轮次一一对应：

```json
{
  "row_id": "r0001",
  "id": "h01",
  "turns": ["..."],
  "A": ["..."],
  "B": ["..."],
  "vote": "",
  "notes": ""
}
```

## 3. 人工填写并计分

评审看完整三轮后，在每行填写一个 `vote`：

| 值 | 含义 |
| --- | --- |
| `A` | A 整体更好 |
| `B` | B 整体更好 |
| `tie` 或 `平` | 两者相当 |
| 空字符串或 `null` | 尚未评价，不计胜负 |

`notes` 可记录理由，不参与自动计分。不要用工具预填胜负。

```powershell
python -X utf8 tools/role_eval/blind.py score `
  --sheet .temp/role-eval/review.json `
  --key .temp/role-eval/private-key.json `
  --output .temp/role-eval/summary.json
```

`--output` 可省略；省略时汇总 JSON 只打印到终端。汇总字段含义：

- `total`：总组数；`scored`：已评组数，包含平局；`unscored`：未评组数；`ties`：平局组数。
- `personas`：解盲后按 `persona_id` 汇总 `wins`、`losses`、`ties`、`unscored`。
- 每组的平局计入双方 `ties`，未评计入双方 `unscored`；CLI 不补全、不猜测空票。

## 4. 虚构小样自测

```powershell
python -X utf8 tools/role_eval/blind.py selftest
python -X utf8 tools/role_eval/blind.py --help
```

`selftest` 在项目 `.temp` 下创建临时目录，使用纯虚构角色和投票检查：对齐失败拒绝、身份遮罩、随机 A/B 映射、胜/负/平/未评计分。退出时自动清理临时文件。成功输出为：

```text
SELFTEST_OK：仅验证离线打包、匿名遮罩与计分逻辑；未执行人工或模型评测。
```

该自测不是角色效果评测，也不产生可对外报告的胜率。真实结论只能来自另行取得的真实回复与人工投票。

> AI生成
