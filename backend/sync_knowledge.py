"""Inspect or retry knowledge sync without starting the app or calling a model."""
import argparse
import json
import sys

from app.database import SessionLocal
from app.services import knowledge_sync as sync


def main():
    parser = argparse.ArgumentParser(description="知识库发布快照")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("check", help="只读预览启动时的变更")
    commands.add_parser("apply", help="将快照增量应用到已有数据库，保留冲突")
    export = commands.add_parser("export", help="重新导出已审核内容，保留冲突")
    export.add_argument("--prefer-local", metavar="KEY", help="仅对选定标识使用本地已审核内容解决冲突")
    args = parser.parse_args()
    with SessionLocal() as db:
        try:
            if args.action == "export":
                report = sync.export_snapshot(db, prefer_local=args.prefer_local)
                if args.prefer_local and not report["exported"]:
                    print("未写入。请确认标识对应已审核内容，或检查是否已同步。")
                    return 1
            else:
                report = sync.apply_snapshot(db, preview=args.action == "check")
        except Exception as exc:
            db.rollback()
            print(f"同步失败 ({type(exc).__name__})，请检查数据库结构、快照格式及文件权限。", file=sys.stderr)
            if isinstance(exc, ValueError):
                print(str(exc), file=sys.stderr)
            return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["conflict"] or report.get("protected") else 0


if __name__ == "__main__":
    raise SystemExit(main())
