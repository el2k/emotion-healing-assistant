"""Offline regression coverage for backup scope and fresh vs populated imports."""
import sys

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import backup_data
import migrate_to_pg
from app import database
from app.models import KnowledgeArticle, KnowledgeRevision


def test_backup_selects_only_present_project_tables():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.connection.driver_connection.create_function("current_schema", 0, lambda: "main")
        conn.exec_driver_sql("CREATE TABLE unrelated(id INTEGER)")
        with pytest.raises(RuntimeError):
            backup_data.postgres_table_args(conn)
        KnowledgeArticle.__table__.create(conn)
        article = '--table="main"."knowledge_articles"'
        assert backup_data.postgres_table_args(conn) == [article]
        KnowledgeRevision.__table__.create(conn)
        assert set(backup_data.postgres_table_args(conn)) == {
            article, '--table="main"."knowledge_revisions"'
        }
    engine.dispose()


@pytest.mark.parametrize("occupied", [False, True])
def test_article_and_history_migrate_together(monkeypatch, tmp_path, occupied):
    src = tmp_path / "source.db"
    source = create_engine(f"sqlite:///{src}")
    KnowledgeArticle.__table__.create(source)
    KnowledgeRevision.__table__.create(source)
    with Session(source) as session:
        session.add(KnowledgeArticle(id=1, title="已编辑", views=52, live_revision=1,
                                     stable_key="kb.test", revision=2, pending='{"title":"草稿"}'))
        session.flush()
        for n, title in enumerate(("已编辑", "草稿"), 1):
            session.add(KnowledgeRevision(article_id=1, number=n, stable_key="kb.test",
                                          payload='{"title":"%s"}' % title,
                                          action="legacy" if n == 1 else "draft"))
        session.commit()
    source.dispose()

    # Exercise CLI ordering and skip logic with a local stand-in. PostgreSQL
    # sequence handling itself is checked in the isolated PG rehearsal.
    target = create_engine("sqlite://")
    with target.connect() as conn:
        conn.connection.driver_connection.create_function("pg_get_serial_sequence", 2, lambda *_: None)
        if occupied:
            KnowledgeArticle.__table__.create(conn)
            conn.exec_driver_sql("INSERT INTO knowledge_articles (id,title) VALUES (1,'目标原文')")
            conn.commit()
    monkeypatch.setattr(database, "engine", target)
    monkeypatch.setattr(database, "IS_POSTGRES", True)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=target))
    monkeypatch.setattr(sys, "argv", ["migrate_to_pg.py", "--sqlite", str(src)])
    for _ in range(2):
        assert migrate_to_pg.main() == 0
        with Session(target) as session:
            article = session.query(KnowledgeArticle).one()
            assert article.title == ("目标原文" if occupied else "已编辑")
            assert session.query(KnowledgeRevision).count() == (0 if occupied else 2)
            if not occupied:
                assert article.views == 52 and article.live_revision == 1 and article.revision == 2
                assert article.pending == '{"title":"草稿"}'
    target.dispose()
