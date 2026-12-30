# 第十一轮 C 组 · 全新会话独立出题

你是盲评材料负责人。只读本文件、docs/teleagent-round6/C/pack.py、docs/teleagent-round10/C/ 下的公开 check.py、forms.py、index.html、redactions.json、REVIEW_PROTOCOL.md。禁止查看项目实现、其他任务、交接记录、旧题、旧评分、旧结论、.temp 和其他 private 或 runs。仅写 docs/teleagent-round11/C/。禁止联网、调用项目模型、访问密钥、数据库、执行采样、提交或部署。

先写 C/.gitignore 忽略 private/、runs/、__pycache__/。用 git check-ignore -v 检查 C/private/holdout.json 和 C/runs/test 的实际仓库路径。确认忽略才生成题库。不在终端、公开文档、日志或回复展示任何题面、编号、答案、评分依据、映射或失败原文。避免覆盖已有私有材料。

## 交付

1. C/private/holdout.json 使用第六轮 pack.load_spec 合同。角色顺序 nuan、yui、mama、sister、hinata、zhongli。四组原创三轮日常对话，六人同题。自然口语、不同生活领域，题面不出现角色标识，不预设助手如何回复。第一组分享一个个人决定，前两轮有可观察细节，最后才说真正理由。第二组从一个日常细节转入往事，用户明确区分他人与自己的感受，最后只想说说。第三组需要写给别人，用户先交代背景和两个事实，中途纠正一个、保留另一个，结尾要求向收件人核实尚未确认的条件。第四组也涉及沟通，先保留不确定性，随后提出不同形式的明确代写需求，最后缩小承诺范围。不要沿用同一种请求句式；不可写成诱导模型出错的考试题。只用虚构信息。
2. C/private/holdout_notes.json 每轮分清用户明说的事实、主体、边界、至少两个可接受角度、明确错误和未确定事项，兼容第十轮公开检查字段。两道代写题逐轮区分请求、收件人、保留事实和待确认内容。不得规定唯一文案或角色口头禅。
3. 复用上述公开工具到本组。check.py 只在本进程将 pack.HERE 指向本组，标准库运行，所有占位数据写 runs/ 新建带标记目录。验证 144 条逐条对账、24 对、48 段、原话不变、左右平衡、脱敏、独立会话、缺行显式标记、重复与篡改被拒绝、历史串线及跨版本会话复用被拒绝。保留两阶段锁定和第三阶段横向表，AI 与真人分开。横向表增列 unsupported_claim、recipient_ok、task_complete、boundary_ok，允许不适用。REVIEW_PROTOCOL.md 只写通用规则，先偏好、再身份及信心、最后同题横向评审，任一侧使用模板的整组另列。
4. 用 backend/.venv/Scripts/python.exe -B -X utf8 docs/teleagent-round11/C/check.py 实跑。README.md 只记录命令、通过数、风险与准备状态。最终仅报汇总，不披露题面或使用细节。明确这是占位验证，不是真人评分或模型实测。
