"""Two independent installations sharing a private copy of the reviewed snapshot."""
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app import database
from app.models import KnowledgeArticle as Article, KnowledgeRevision as Revision
from app.routers import admin_knowledge as admin
from app.services import knowledge_sync as sync
from app.services.knowledge_documents import live

ACTOR = SimpleNamespace(id=101)


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    path = tmp_path / "published.json"
    path.write_bytes(sync.DEFAULT_PATH.read_bytes())
    monkeypatch.setenv("KNOWLEDGE_SNAPSHOT_PATH", str(path))
    return path


def empty_db():
    engine = create_engine("sqlite://")
    Article.__table__.create(engine)
    Revision.__table__.create(engine)
    return Session(engine)


def by_key(db, key):
    return db.query(Article).filter_by(stable_key=key).one()


def edit(db, a, **fields):
    return admin.save_draft(a.id, {"revision": a.revision, **fields}, db, ACTOR)


def review(db, a, action="publish", number=None):
    change = admin.Transition(action=action, revision=a.revision, number=number)
    result = admin.review(a.id, change, db, ACTOR)
    assert "snapshot_warning" not in result, result.get("snapshot_warning")
    return result


def test_boot_twice_with_distributed_snapshot(snapshot, monkeypatch):
    with empty_db() as db:
        monkeypatch.setattr(database, "engine", db.bind)
        monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=db.bind, autoflush=False))
        database.init_db()
        database.init_db()
        items = sync.read_snapshot(snapshot)
        assert len(items) == db.query(Article).count() == db.query(Revision).count()
        assert db.query(Article).filter(Article.public()).count() == sum(
            row["enabled"] and row["document"]["kind"] == "article" for row in items.values())
        for a in db.query(Article):
            item = items[a.stable_key]
            assert live(a) == item["document"]
            assert bool(a.live_revision) == item["enabled"]
            assert not a.pending and a.sync_token == sync.token(item)


def test_export_sync_replay_disable_and_restore(snapshot):
    key = "work.extra"
    original = snapshot.read_bytes()
    with empty_db() as source, empty_db() as target:
        for db in (source, target):
            sync.apply_snapshot(db)
        first = by_key(source, key)
        other = by_key(target, key)
        other.views = 96
        pk = other.id
        target.commit()
        edit(source, first, content="新发布的文章内容")
        assert snapshot.read_bytes() == original
        review(source, first)
        assert sync.apply_snapshot(target, preview=True)["updated"] == [key]
        assert other.content != first.content
        assert sync.apply_snapshot(target)["updated"] == [key]
        assert other.content == first.content and other.views == 96 and other.id == pk
        assert other.revision == 2 and other.live_revision == 2
        assert sync.apply_snapshot(target)["updated"] == []
        assert other.revision == 2
        edit(source, first, content="请勿提交待审资料")
        review(source, first, "disable")
        assert "请勿提交待审资料" not in snapshot.read_text("utf8")
        disabled = sync.read_snapshot(snapshot)[key]
        assert not disabled["enabled"] and disabled["document"]["content"] == "新发布的文章内容"
        sync.apply_snapshot(target)
        assert not other.live_revision and other.revision == 3
        assert target.get(Revision, (other.id, 3)).action == "sync_disable"
        with empty_db() as fresh:
            sync.apply_snapshot(fresh)
            stopped = by_key(fresh, key)
            assert not stopped.live_revision and not stopped.pending
            with pytest.raises(admin.HTTPException) as exc:
                admin.delete(stopped.id, fresh)
            assert exc.value.status_code == 409
        before = snapshot.read_bytes()
        review(source, first, "restore", 1)
        assert snapshot.read_bytes() == before
        review(source, first)
        sync.apply_snapshot(target)
        assert other.live_revision and other.views == 96
        assert live(other) == json.loads(original)["items"][key]["document"]
        snapshot.write_bytes(original)
        assert key in sync.apply_snapshot(target)["conflict"]
        assert other.revision == 4


def test_local_drift_draft_and_divergent_branch_are_protected(snapshot):
    initial = snapshot.read_bytes()
    with empty_db() as source, empty_db() as target:
        for db in (source, target):
            sync.apply_snapshot(db)
        by_key(target, "work.extra").content = "本机手工修改"
        target.commit()
        edit(target, by_key(target, "work.messages"), content="保留我的草稿")
        item = by_key(target, "sleep.replay")
        edit(target, item, content="本地分支")
        review(target, item)
        snapshot.write_bytes(initial)
        for key in ("work.extra", "work.messages", "sleep.replay", "sleep.tomorrow"):
            obj = by_key(source, key)
            edit(source, obj, content="上游分支修改")
            review(source, obj)
        remote = snapshot.read_bytes()
        report = sync.apply_snapshot(target)
        assert set(report["protected"]) == {"work.extra", "work.messages"}
        assert report["conflict"] == ["sleep.replay"]
        assert report["updated"] == ["sleep.tomorrow"]
        assert item.content == "本地分支"
        assert by_key(target, "work.extra").content == "本机手工修改"
        assert "保留我的草稿" in by_key(target, "work.messages").pending
        assert "sleep.replay" in sync.export_snapshot(target)["conflict"]
        assert snapshot.read_bytes() == remote
        sync.export_snapshot(target, prefer_local="sleep.replay")
        assert sync.read_snapshot(snapshot)["sleep.replay"]["document"]["content"] == "本地分支"


def test_legacy_article_preserved_and_newly_approved_item_exported(snapshot):
    with empty_db() as db:
        items = sync.read_snapshot(snapshot)
        legacy = Article(id=1, title="本机改过标题", content="保留旧文章", views=99)
        original = Article(id=2, **items["legacy-2"]["document"])
        db.add_all([legacy, original])
        db.commit()
        result = sync.apply_snapshot(db)
        assert "legacy-1" in result["protected"] and "legacy-2" in result["adopted"]
        assert legacy.content == "保留旧文章" and legacy.views == 99
        assert not original.stable_key and original.sync_token
        draft = admin.create_draft(admin.Document(
            title="不在快照里的新条目", content="全新内容", source="可靠来源", category="练习"), db, ACTOR)
        a = db.get(Article, draft["id"])
        assert a.stable_key not in sync.read_snapshot(snapshot)
        sync.export_snapshot(db)
        assert a.stable_key not in sync.read_snapshot(snapshot)
        review(db, a)
        entry = sync.read_snapshot(snapshot)[a.stable_key]
        assert entry["enabled"] and entry["document"]["content"] == "全新内容"
        assert "保留旧文章" not in snapshot.read_text("utf8")
        with empty_db() as target:
            sync.apply_snapshot(target)
            assert by_key(target, a.stable_key).content == a.content


def test_invalid_file_and_failed_export_cannot_lose_approved_changes(snapshot, monkeypatch):
    with empty_db() as db:
        raw = snapshot.read_bytes()
        data = json.loads(raw)
        data["items"]["work.extra"]["document"]["scene"]["caution"] = ""
        snapshot.write_text(json.dumps(data))
        with pytest.raises(ValueError):
            sync.apply_snapshot(db)
        assert db.query(Article).count() == 0
        snapshot.write_bytes(raw)
        sync.apply_snapshot(db)
        a = by_key(db, "work.extra")
        edit(db, a, content="在数据库保存成功")
        with monkeypatch.context() as patch:
            def fail(*args):
                raise OSError("readonly")
            patch.setattr(sync, "_write", fail)
            result = admin.review(a.id, admin.Transition(revision=a.revision, action="publish"), db, ACTOR)
            assert result["snapshot_warning"]
        assert snapshot.read_bytes() == raw
        assert "work.extra" in sync.apply_snapshot(db)["protected"]
        assert a.content == "在数据库保存成功"
        assert sync.export_snapshot(db)["exported"] == ["work.extra"]
        assert sync.read_snapshot(snapshot)["work.extra"]["document"]["content"] == a.content


def test_unreviewed_database_edit_and_unrelated_file_entries(snapshot):
    with empty_db() as db:
        sync.apply_snapshot(db)
        old = snapshot.read_bytes()
        a = by_key(db, "work.extra")
        a.content = "未审核的手工编辑"
        db.commit()
        assert "work.extra" in sync.export_snapshot(db)["conflict"]
        assert snapshot.read_bytes() == old
        # Editing locally must not erase the file's change to a separate key.
        source = json.loads(old)
        del source["items"]["sleep.replay"]
        snapshot.write_text(json.dumps(source, ensure_ascii=False), encoding="utf8")
        assert "sleep.replay" in sync.export_snapshot(db)["conflict"]
        sync.apply_snapshot(db)
        assert by_key(db, "sleep.replay").live_revision
        assert a.content == "未审核的手工编辑"


def test_unrelated_upstream_update_and_skip_generations(snapshot):
    with empty_db() as source, empty_db() as target:
        for db in (source, target):
            sync.apply_snapshot(db)
        a = by_key(source, "work.extra")
        for content in ("第一次修改", "第二次修改"):
            edit(source, a, content=content)
            review(source, a)
        b = by_key(target, "work.messages")
        review(target, b, "disable")
        assert sync.apply_snapshot(target)["updated"] == ["work.extra"]
        assert by_key(target, "work.extra").content == "第二次修改"
        sync.apply_snapshot(source)
        assert not by_key(source, "work.messages").live_revision
        assert sync.export_snapshot(source) == {"exported": [], "conflict": []}
