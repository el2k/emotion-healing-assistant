# 第十轮 C 组

使用本机未纳入 Git 的 private 题库。运行 `backend/.venv/Scripts/python.exe -X utf8 -B docs/teleagent-round10/C/check.py`，每次在 runs 下创建带标记的新目录，保留旧结果。检查程序复用第六轮打包器和第九轮的公开反例，在本进程重定向输出。失败详情只写本地。换机时单独迁移私有文件，缺失时退出。

[评审流程](REVIEW_PROTOCOL.md)配套两阶段网页和三阶段 CSV。占位包的 private/forms 下有两套空表。实测包完成后由协调人运行 `backend/.venv/Scripts/python.exe -B -X utf8 docs/teleagent-round10/C/forms.py <包目录>` 生成对应表，目录须位于本组 runs 下。只分阶段发放匿名文件，不直接共享整个包。

本次由同一 Codex 在两版冻结后制作题库，未实现独立新会话出题。须由未接触题面和映射的评审者另行评审。自测没有调用真实模型，没有真人评分。

本机复跑 38 项通过，0 项失败。144 条占位回复逐条对账，24 组配对、48 段单侧和两套分阶段空表已验证。缺行明确标记不完整，其余七项异常按预期拒绝。
