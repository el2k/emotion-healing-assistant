"""Export shareable development defaults or package a private data backup."""
import argparse
import os
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from sqlalchemy import create_mock_engine, inspect, text

from app.config import BASE_DIR, settings
from app.database import Base, engine
from app.services.llm_models import MODEL_SEED_PATH, export_models


def postgres_table_args(conn) -> list[str]:
    """Scope pg_dump to the project's actual tables, including pre-upgrade schemas."""
    schema = conn.execute(text("SELECT current_schema()")).scalar_one()
    existing = set(inspect(conn).get_table_names(schema=schema))
    quote = conn.dialect.identifier_preparer.quote_identifier
    tables = []
    for table in Base.metadata.sorted_tables:
        if table.name in existing:
            tables.append(f"--table={quote(schema)}.{quote(table.name)}")
        else:
            print(f"源库未建表，备份跳过 {table.name}")
    # An empty --table list would turn a scoped backup into a whole-database dump.
    if not tables:
        raise RuntimeError("当前 schema 没有项目表，已中止备份")
    return tables


def dump_postgres(destination: Path, image: str) -> None:
    with engine.connect() as conn:
        table_args = postgres_table_args(conn)
    url = engine.url.set(drivername="postgresql")._replace(password=None)
    if url.host in {"localhost", "127.0.0.1", "::1"}:
        url = url.set(host="host.docker.internal")
    url = url.difference_update_query(["password"])
    env = dict(
        os.environ,
        BACKUP_DATABASE_URL=url.render_as_string(hide_password=False),
        PGPASSWORD=str(engine.url.query.get("password", engine.url.password) or ""),
    )
    with destination.open("wb") as output:
        subprocess.run(
            [
                "docker", "run", "--rm", "-e", "BACKUP_DATABASE_URL", "-e", "PGPASSWORD",
                "--entrypoint", "sh", image, "-c",
                'exec pg_dump --no-password --format=custom --data-only --strict-names '
                '--dbname="$BACKUP_DATABASE_URL" "$@"', "pg_dump", *table_args,
            ],
            env=env, stdout=output, check=True,
        )


def write_postgres_schema(destination: Path) -> None:
    # 从项目模型生成标准 PostgreSQL DDL，避免带入源数据库发行版的私有属性。
    with destination.open("w", encoding="utf-8") as output:
        def write_ddl(statement, *args, **kwargs):
            output.write(str(statement.compile(dialect=schema_engine.dialect)).strip() + ";\n\n")

        schema_engine = create_mock_engine("postgresql://", write_ddl)
        Base.metadata.create_all(schema_engine)


def dump_sqlite(destination: Path) -> None:
    database = engine.url.database
    if not database or not Path(database).is_file():
        raise FileNotFoundError("SQLite 数据库文件不存在")
    # 含已提交的 WAL 数据，源文件以只读方式打开。
    source_uri = Path(database).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(source_uri, uri=True)) as source:
        with closing(sqlite3.connect(destination)) as target:
            source.backup(target)


def backup(image: str) -> None:
    backup_dir = BASE_DIR / "data" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    destination = backup_dir / f"healing-{stamp}.zip"
    upload_dir = Path(settings.UPLOAD_DIR)
    with TemporaryDirectory(dir=backup_dir) as temp:
        postgres = engine.dialect.name == "postgresql"
        database = Path(temp) / ("database.dump" if postgres else "healing.db")
        schema = Path(temp) / "schema.sql"
        if postgres:
            dump_postgres(database, image)
            write_postgres_schema(schema)
        else:
            dump_sqlite(database)
        archive = Path(temp) / destination.name
        with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
            bundle.write(database, database.name)
            if postgres:
                bundle.write(schema, schema.name)
            for path in sorted(upload_dir.rglob("*")):
                if path.is_file() and not path.is_symlink():
                    bundle.write(path, Path("uploads") / path.relative_to(upload_dir))
        archive.replace(destination)
    print(f"私有备份已保存到 {destination}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("export-models", help="更新可提交到 Git 的模型配置 JSON")
    private = commands.add_parser("backup", help="打包数据库与上传文件到 Git 忽略目录")
    private.add_argument("--postgres-image", default="postgres:17",
                         help="用于运行 pg_dump 的 Docker 镜像，主版本应不低于服务端")
    args = parser.parse_args()
    if args.command == "export-models":
        count = export_models()
        print(f"已导出 {count} 条模型配置到 {MODEL_SEED_PATH}")
    else:
        backup(args.postgres_image)


if __name__ == "__main__":
    main()
