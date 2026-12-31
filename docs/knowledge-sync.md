# 知识库跨环境同步

[发布快照](../backend/seed/knowledge-published.json)是新环境的默认知识来源。首份快照包含 18 篇长文和 12 张场景卡，均已启用。每条保存稳定标识、审核后的正文、来源、触发与排除条件、启用状态以及先前版本的内容指纹。草稿、历史正文、管理员账号、阅读量、聊天、评价和密钥均留在本机。

## 日常操作

1. 在[知识库管理](knowledge-admin.md)保存草稿并试搜。审核启用或停用后，后端先提交数据库，再原子替换 JSON。Docker 已将 backend/seed 挂载到宿主机。恢复历史只生成草稿，不导出。停用一条还有草稿的资料时，导出上次已审核内容及停用状态。
2. 在提交前检查 `git diff -- backend/seed/knowledge-published.json`。正文和来源会随 Git 分享，审核时检查这些字段是否适合共享。程序不执行 Git 提交、推送或拉取。两边都有文件改动时，先保留各自的版本，再核对差异。不要直接改正文、状态或版本指纹来跳过审核。
3. 另一台电脑拉取已推送的提交后，在项目根目录执行 `docker compose up -d --build --force-recreate --no-deps app`。仅更新 JSON 并且已安装本版服务时，也可执行下面的 check 和 apply，无需重建容器。直接运行后端则在服务启动时同步。
4. 新库从快照创建独立本地版本。每个库的历史编号不同，不能用数据库 ID 或 v3 等本地版本号跨库匹配。已有数据库按稳定标识增量处理。重复启动不增加版本，不覆盖统计。已停用条目保留历史且不参与聊天和前台阅读。文件缺少某条时，不删除对应数据库记录。

## 检查、修复和冲突

在仓库根目录运行。直接运行 Python 时进入 backend 目录，用项目虚拟环境执行对应命令。

```powershell
docker compose exec -T app python sync_knowledge.py check
docker compose exec -T app python sync_knowledge.py apply
docker compose exec -T app python sync_knowledge.py export
```

- `check` 只读预览。首次使用本版需先让服务启动完成补列。输出的 added 为新增，updated 为可更新，adopted 为内容相同只登记同步基线，unchanged 为已一致。
- `apply` 只应用安全变更。数据库新列 sync_token 记录上次对齐的代次和指纹。只有本地内容及状态仍符合基线、且上游版本记录包含这份基线，才自动更新。protected 表示有草稿、本地差异或无法判断来源。conflict 表示同名异条、旧分支或版本分叉等。保留原有内容，其他无冲突项正常同步。
- `export` 用于修复审核已成功但文件写入失败的情况。先恢复目录写权限，若快照丢失，从 Git 恢复后再运行。命令不会覆盖文件中有分歧的版本，也不会把未审核的草稿或直接改库的正文写入 Git。
- 如发生分叉，对照两边已审核版本和草稿，先在管理后台合并并重新审核。确认要以本地审核结果更新文件时，仅对指定条目执行 `docker compose exec -T app python sync_knowledge.py export --prefer-local work.extra`，将示例标识替换成实际冲突项。再核对文件差异。停用、撤回或恢复内容通过管理后台完成。
- 命令返回 0 表示完成，1 表示有保留、冲突或指定条目未写入，2 表示执行错误。文件格式错误会拒绝整批应用，检查服务日志。快照不能代替完整数据库备份。

默认读取 `backend/seed/knowledge-published.json`。可用环境变量 `KNOWLEDGE_SNAPSHOT_PATH` 指定独立路径，空字符串关闭快照读写。关闭或缺少文件时仅向空库填充原始长文。旧的 `knowledge-scenes.json` 保留为批量导入示例和回归样本，不参与启动同步。

## 本机验证

- 在全新 Docker SQLite 和独立 PostgreSQL 实例各启动两次，均为 30 条知识，公开阅读列表为 18 篇。独立 PostgreSQL 还通过管理接口验证了保存草稿、停用和再发布。
- 在 backend 目录运行 `python -m pytest -q tests/test_knowledge_sync.py` 验证版本跳跃、本地修改、多人分叉、重复启动、错误恢复与私有草稿隔离。全量 844 项通过。
- 本机现有库首次对齐 30 条，随后 check 为 30 条 unchanged。逐字段比对原有数据和 36 条历史，内容一致。发布前私有备份在 Git 忽略目录 `backend/data/backups/healing-20261231T085222412203Z.zip`，已验证压缩包和 pg_restore 表清单。前一版镜像保留为 `emotion-healing-assistant:before-kbsync-da1b56b2`。只回退镜像不会撤销库中已生效的知识变更。
