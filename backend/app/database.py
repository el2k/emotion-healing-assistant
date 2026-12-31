# -*- coding: utf-8 -*-
"""数据库引擎与会话管理：双驱动（PostgreSQL 优先 / SQLite 回落）。

- DATABASE_URL 配置了 PostgreSQL 时走 psycopg 驱动：
  连接池 5 常驻 + 5 溢出（服务端总上限 100、多项目共享，本项目不超过 10），
  pool_pre_ping 防止共享实例上空闲连接被回收导致的第一请求失败；
- 否则回落本地 SQLite（开发/测试模式）。SQLite 连接默认开启外键约束并尽量启用 WAL——
  模型里声明的 ON DELETE CASCADE 需要外键开关才会生效，否则删用户会留下一堆孤儿行。
- 时间约定：库内一律存 UTC（timestamptz）；展示与按天统计的时区见 timeutil.py。
"""
from __future__ import annotations

import logging

from sqlalchemy import Column, DefaultClause, create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.event import listens_for
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.schema import CreateColumn

from .config import BASE_DIR, settings

logger = logging.getLogger(__name__)

# 确保数据目录存在（SQLite 模式需要；JWT 密钥文件也落在这里）
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

IS_POSTGRES = bool(settings.DATABASE_URL)


def _build_engine() -> Engine:
    if IS_POSTGRES:
        url = settings.DATABASE_URL
        # 统一使用 psycopg3 驱动标识（兼容 postgresql:// / postgres:// 前缀）
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                url = "postgresql+psycopg://" + url[len(prefix):]
                break
        return create_engine(
            url,
            echo=False,
            pool_size=5,          # 常驻连接
            max_overflow=5,       # 峰值溢出（合计 ≤10，多项目共享 100 上限内）
            pool_pre_ping=True,   # 取连接前探活，规避共享实例断连
            pool_recycle=1800,    # 30 分钟回收，避免长连接被服务端掐断
        )
    db_path = settings.DB_PATH
    url = db_path if db_path.startswith("sqlite:///") else f"sqlite:///{db_path}"
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False, "timeout": 10},  # timeout = 写锁等待秒数
        echo=False,
    )

    wal_warned = False

    @listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record) -> None:
        nonlocal wal_warned
        cur = dbapi_conn.cursor()
        try:
            cur.execute("PRAGMA foreign_keys=ON")
            try:
                # WAL 让读写互不阻塞；个别挂载方式（如 Docker Desktop 的 grpcfuse）不支持
                # 它需要的共享内存，失败时保持默认日志模式即可，不影响功能
                cur.execute("PRAGMA journal_mode=WAL")
            except Exception:  # noqa: BLE001
                if not wal_warned:
                    wal_warned = True
                    logger.warning("SQLite 无法启用 WAL（常见于不支持共享内存的挂载目录），"
                                   "继续使用默认日志模式", exc_info=True)
        finally:
            cur.close()

    return engine


DATABASE_URL = settings.DATABASE_URL  # 向后兼容引用（SQLite 模式下为空串）
engine = _build_engine()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def get_db():
    """FastAPI 依赖：请求级数据库会话。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(*, seed_defaults: bool = True) -> None:
    from . import models  # noqa: F401  确保模型已注册
    Base.metadata.create_all(bind=engine)
    try:
        _ensure_columns()
        _cleanup_orphans()
    except Exception:  # noqa: BLE001
        # 迁移失败不应拖垮启动：日志里会给出原因，接口报错时按堆栈排查
        logger.exception("数据库轻量迁移失败，请检查表结构")
        if not seed_defaults:
            raise
    if seed_defaults:
        seed_initial_data()


def seed_initial_data() -> None:
    """Data migrations must import the source before populating empty tables."""
    _seed_llm_models()
    _seed_knowledge()


# ---------- 轻量自动迁移 ----------

def _ensure_columns() -> None:
    """按模型定义补齐「已存在的表」里缺失的列与索引（SQLite 与 PostgreSQL 通用）。

    create_all 只建新表、不会改旧表。这里只做加法：不删列、不改类型。
    非空且没有默认值的列无法安全补齐，只告警。
    """
    inspector = inspect(engine)
    preparer = engine.dialect.identifier_preparer
    dialect = engine.dialect
    existing_tables = set(inspector.get_table_names())
    added: list[str] = []
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            db_cols = {c["name"] for c in inspector.get_columns(table.name)}
            for col in table.columns:
                if col.name in db_cols:
                    continue
                has_default = col.default is not None or col.server_default is not None
                if not (col.nullable or has_default):
                    logger.warning("表 %s 缺少非空列 %s，无法自动补齐，需手工迁移",
                                   table.name, col.name)
                    continue
                # 把 Python 侧的标量默认值转成列默认值，保证旧数据行的取值与新插入一致
                server_default = col.server_default
                if server_default is None and col.default is not None and col.default.is_scalar:
                    server_default = DefaultClause(col.default.arg)
                ddl_col = str(CreateColumn(
                    Column(col.name, col.type, nullable=col.nullable,
                           server_default=server_default)).compile(dialect=dialect))
                conn.execute(text(
                    f"ALTER TABLE {preparer.quote(table.name)} ADD COLUMN {ddl_col}"))
                added.append(f"{table.name}.{col.name}")
            for index in sorted(table.indexes, key=lambda i: i.name):
                if index.unique:
                    _dedupe_for_unique_index(conn, table, index, preparer)
                index.create(bind=conn, checkfirst=True)
    if added:
        logger.info("数据库已自动补齐缺失列：%s", ", ".join(added))


def _dedupe_for_unique_index(conn, table, index, preparer) -> None:
    """给旧表补唯一索引前，先去掉会让建索引失败的重复行（保留 id 最小的一行）。"""
    pk = table.primary_key.columns
    cols = [c.name for c in index.columns]
    if len(pk) != 1 or any(c.name not in table.columns for c in index.columns):
        return
    pk_name = pk[0].name
    col_sql = ", ".join(preparer.quote(c) for c in cols)
    t = preparer.quote(table.name)
    removed = conn.execute(text(
        f"DELETE FROM {t} WHERE {preparer.quote(pk_name)} NOT IN "
        f"(SELECT MIN({preparer.quote(pk_name)}) FROM {t} GROUP BY {col_sql})")).rowcount
    if removed:
        logger.info("表 %s 已去除 %s 行重复数据以满足唯一索引 %s", table.name, removed, index.name)


def _cleanup_orphans() -> None:
    """SQLite 专用：清理违反外键的孤儿行（PG 上外键由数据库保证，无需处理）。

    SQLite 默认不校验外键，旧版本删用户时只清了部分表，user_wiki_entries / points_ledger /
    agent_trace_logs 等会残留已删除用户的数据。SQLite 的自增主键还会被新注册用户复用，
    这些残留行就会「挂」到新用户名下。按模型声明的外键逐表清理，语义等同于当初
    ON DELETE CASCADE 本该删除的内容。
    """
    if IS_POSTGRES:
        return
    total = 0
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            for fk in table.foreign_keys:
                parent, child_col = fk.column.table.name, fk.parent.name
                parent_col = fk.column.name
                sql = (f"DELETE FROM {table.name} WHERE {child_col} IN "
                       f"(SELECT t.{child_col} FROM {table.name} t "
                       f"LEFT JOIN {parent} p ON p.{parent_col} = t.{child_col} "
                       f"WHERE p.{parent_col} IS NULL)")
                total += conn.execute(text(sql)).rowcount or 0
    if total:
        logger.info("已清理 %s 行归属已删除用户/会话/帖子的孤儿数据", total)


def _seed_llm_models() -> None:
    """每次启动增量补齐 LLM 模型池种子（已有记录不覆盖）。"""
    from .services.llm_models import ensure_seed
    db = SessionLocal()
    try:
        ensure_seed(db)
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("LLM 模型池种子写入失败")
    finally:
        db.close()


def _seed_knowledge() -> None:
    """Apply approved changes on each boot. Older installations can use the built-in fallback."""
    from .services import knowledge_sync
    from .routers.knowledge import seed_articles
    db = SessionLocal()
    try:
        path = knowledge_sync.snapshot_path()
        if path is None or not path.is_file():
            seed_articles(db)
        else:
            report = knowledge_sync.apply_snapshot(db)
            logger.info("知识库启动同步 %s", report)
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.error("知识库快照同步失败，已回滚。请执行 python sync_knowledge.py check 查看详情。")
    finally:
        db.close()
