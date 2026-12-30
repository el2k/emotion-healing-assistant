# 第十一轮 C 组 · 盲评材料准备状态

本目录只放公开工具与规程。题库、逐轮评审依据、私有映射、检查明细与全部占位运行数据都在被忽略的 private/ 与 runs/ 内，不入库、不对外发放。本组尚未采集任何真实回复，未做真人评审，也未调用任何模型。

## 命令（仓库根目录 PowerShell）

```powershell
# 1. 确认忽略规则对实际仓库路径生效
git check-ignore -v docs/teleagent-round11/C/private/holdout.json docs/teleagent-round11/C/runs/test

# 2. 占位验证（标准库，离线；占位数据写入 runs/ 新建带标记目录）
& 'backend\.venv\Scripts\python.exe' -B -X utf8 docs/teleagent-round11/C/check.py

# 3. 正式采集后由协调人打包（示例，输出目录须为新建空目录）
& 'backend\.venv\Scripts\python.exe' -B -X utf8 docs/teleagent-round6/C/pack.py prepare `
    --a <A.jsonl> --b <B.jsonl> --label-a <verA> --label-b <verB> `
    --model <model> --temperature <t> `
    --cases docs/teleagent-round11/C/private/holdout.json `
    --redactions docs/teleagent-round11/C/redactions.json `
    --out docs/teleagent-round11/C/runs/<new_run>

# 4. 生成评审表（AI 与真人各三张空表）
& 'backend\.venv\Scripts\python.exe' -B -X utf8 docs/teleagent-round11/C/forms.py `
    docs/teleagent-round11/C/runs/<new_run>/package
```

## 通过数

占位验证 56 项检查全部通过（56/56，失败 0）：含 24 对第一阶段配对、48 段第二阶段单侧、144 条占位回复逐条哈希对账、7 项负向拒绝、1 项缺行显式标记，以及横向表增列与不适用取值校验。运行目录为 runs/ 下新建带 synthetic 标记的临时目录，明细只写入 private/check_detail.json。

## 风险

- 本轮全部回复为离线虚构占位文本，只能证明打包与评审链路可用，不能证明任何版本偏好、角色辨识度或安全表现。
- 公开工具沿用第六轮版本，仅在本进程内把输出根重定向到本组；工具文件本身未修改，跨轮复用同一 TOOL_ID，发放时须核对材料指纹，避免与其他轮材料混用。
- 横向表新增四列判定，非代写题存在不适用项；若评审者留空或误填，汇总前需按规程校验。
- 真实采集须两版各自独立空会话、同模型同温度，缺行与异常会显式占位并标记不完整，不得静默丢弃。
- private/ 与 runs/ 已被忽略，但本地文件仍含题面与映射，勿随公开材料一并转发。

## 准备状态

公开工具、规程、忽略规则与占位验证已就位；题库与逐轮评审依据已在本地私有目录生成。等待正式采集两版回复后，方可进入真人/AI 评审。

> AI生成
