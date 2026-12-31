"""Transport approved knowledge between databases without exporting draft history."""
import hashlib
import json
import logging
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from sqlalchemy import text

from ..config import BASE_DIR
from ..models import KnowledgeArticle as Article, KnowledgeRevision as Revision
from .knowledge_documents import Document, current, live, project, snapshot, stable, validate

logger = logging.getLogger(__name__)
_lock = Lock()
DEFAULT_PATH = BASE_DIR / "seed" / "knowledge-published.json"
SYNC_ACTIONS = ("sync_enable", "sync_disable")


def snapshot_path():
    path = os.getenv("KNOWLEDGE_SNAPSHOT_PATH", str(DEFAULT_PATH))
    return Path(path) if path else None


def fingerprint(entry):
    # Views, local IDs, local revision numbers and pending drafts are deliberately absent.
    value = [entry["enabled"], entry["document"]]
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def token(entry):
    return f'{len(entry["ancestors"])}:{fingerprint(entry)}'


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("快照存在重复字段或稳定标识")
        result[key] = value
    return result


def _validate(data):
    if (not isinstance(data, dict) or set(data) != {"format", "items"}
            or data["format"] != 1 or not isinstance(data["items"], dict) or not data["items"]):
        raise ValueError("知识库快照格式错误或为空")
    titles = set()
    for key, entry in data["items"].items():
        if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{1,79}", key):
            raise ValueError("知识条目标识无效")
        if (not isinstance(entry, dict) or set(entry) != {"enabled", "document", "ancestors"}
                or type(entry["enabled"]) is not bool or not isinstance(entry["ancestors"], list)
                or not all(isinstance(h, str) and re.fullmatch("[a-f0-9]{64}", h)
                           for h in entry["ancestors"])):
            raise ValueError(f"{key} 状态或版本记录无效")
        try:
            doc = validate(Document.model_validate(entry["document"], strict=True), publish=True)
        except Exception as exc:
            raise ValueError(f"{key} 未通过发布校验") from exc
        if doc != entry["document"] or doc["title"].casefold() in titles:
            raise ValueError(f"{key} 字段不完整或标题重复")
        titles.add(doc["title"].casefold())
    return data["items"]


def read_snapshot(path):
    return _validate(json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique))


def _write(path, items):
    data = {"format": 1, "items": items}
    _validate(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as directory:
        pending = Path(directory) / path.name
        pending.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8", newline="\n")
        pending.replace(path)


def _lock_db(db):
    # PostgreSQL serializes writers across application workers as well.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(740231, 1)"))


def _entry(a):
    return {"enabled": bool(a.live_revision), "document": live(a), "ancestors": []}


def _decision(a, incoming):
    if a is None:
        return "added"
    if a.pending or a.kind != incoming["document"]["kind"]:
        return "protected"
    local = fingerprint(_entry(a))
    if not a.sync_token:
        # Adopt pre-feature records only when the approved projection agrees exactly.
        return "adopted" if local == fingerprint(incoming) else "protected"
    generation, _, previous = a.sync_token.partition(":")
    if previous != local:
        return "protected"
    if a.sync_token == token(incoming):
        return "unchanged"
    # Each export appends the previous digest. A stale checkout, a divergent
    # branch or an unversioned file edit must not roll back a shared database.
    history = incoming["ancestors"]
    if not generation.isdigit() or int(generation) >= len(history) or history[int(generation)] != local:
        return "conflict"
    return "updated" if local != fingerprint(incoming) else "adopted"


def apply_snapshot(db, *, preview=False):
    """Validate the whole file first. Commit non-conflicting changes together."""
    path = snapshot_path()
    if not path:
        raise ValueError("知识库同步已关闭")
    with _lock:
        if not preview:
            _lock_db(db)
        items = read_snapshot(path)
        query = db.query(Article).order_by(Article.id)
        rows = (query if preview else query.with_for_update()).all()
        by_key = {stable(a): a for a in rows}
        if len(rows) != len(by_key):
            raise ValueError("数据库存在重复知识标识")
        titles = {}
        for a in rows:
            for name in (a.title, current(a)["title"]):
                titles.setdefault(name.casefold(), set()).add(stable(a))
        report = {key: [] for key in ("added", "updated", "adopted", "unchanged", "protected", "conflict")}
        for key, entry in items.items():
            doc = entry["document"]
            a = by_key.get(key)
            action = _decision(a, entry)
            if titles.get(doc["title"].casefold(), set()) - {key}:
                action = "conflict"
            report[action].append(key)
            if preview or action in ("unchanged", "protected", "conflict"):
                continue
            if action == "adopted":
                a.sync_token = token(entry)
                continue
            if a is None:
                a = Article(stable_key=key, revision=1)
                db.add(a)
            else:
                if not a.stable_key:
                    snapshot(db, a, "legacy", None)
                    a.stable_key = key
                a.revision += 1
            project(a, doc)
            a.live_revision = a.revision if entry["enabled"] else 0
            a.sync_token = token(entry)
            db.flush([a])
            snapshot(db, a, "sync_enable" if entry["enabled"] else "sync_disable", None)
        if not preview:
            db.commit()
        if report["protected"] or report["conflict"]:
            logger.warning("知识库已保留本地内容，待核对 %s", report["protected"] + report["conflict"])
        return report


def export_snapshot(db, *, article_id=None, prefer_local=None):
    """Merge only approved projections, keeping unrelated Git entries intact."""
    path = snapshot_path()
    if not path:
        raise ValueError("知识库同步已关闭")
    with _lock:
        _lock_db(db)
        if article_id is not None and not path.exists():
            raise ValueError("请先恢复完整知识库快照")
        items = read_snapshot(path) if path.exists() else {}
        if not items and db.query(Article.id).filter(Article.sync_token.isnot(None)).first():
            raise ValueError("快照缺失，先从 Git 恢复版本记录，再重新导出")
        query = db.query(Article).populate_existing().order_by(Article.id)
        if article_id is not None:
            query = query.filter_by(id=article_id)
        rows = query.with_for_update().all()
        changed, conflicts = [], []
        for a in rows:
            key = stable(a)
            if prefer_local and key != prefer_local:
                continue
            # A never-published draft also has project() fields. Never treat
            # those as a disabled release, even if it has a stable key.
            release = (db.query(Revision).filter(
                Revision.article_id == a.id,
                Revision.action.in_(("publish", "legacy", *SYNC_ACTIONS))
            ).order_by(Revision.number.desc()).first())
            if not release and not a.live_revision:
                continue
            entry = _entry(a)
            old = items.get(key)
            # A SQL edit is not an approval. For pre-history articles, accept
            # only the original built-in text or the agreed snapshot itself.
            if release:
                approved = entry["document"] == json.loads(release.payload)
            elif a.sync_token:
                approved = a.sync_token.partition(":")[2] == fingerprint(entry)
            else:
                from ..knowledge_data import ARTICLES
                approved = any(entry["document"] == Document(**doc).model_dump() for doc in ARTICLES)
            if not approved:
                conflicts.append(key)
                continue
            if old and entry["document"]["kind"] != old["document"]["kind"]:
                conflicts.append(key)
                continue
            if old and fingerprint(old) == fingerprint(entry):
                if not a.sync_token or a.sync_token == token(old):
                    a.sync_token = token(old)
                    continue
            if key != prefer_local and (token(old) if old else None) != a.sync_token:
                conflicts.append(key)
                continue
            if old:
                entry["ancestors"] = [*old["ancestors"], fingerprint(old)]
            items[key] = entry
            a.sync_token = token(entry)
            changed.append(key)
        if changed:
            db.flush()
            _write(path, items)
        db.commit()
        return {"exported": changed, "conflict": conflicts}


def after_review(db, article_id):
    if snapshot_path() is None:
        return {}
    try:
        report = export_snapshot(db, article_id=article_id)
        if not report["conflict"]:
            return {}
    except Exception as exc:
        db.rollback()
        logger.error("已保存审核结果，知识快照导出失败 %s", type(exc).__name__)
    return {"snapshot_warning": "数据库已保存，Git 快照未更新。请检查文件权限或版本冲突后重新导出。"}
