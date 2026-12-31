"""Admin-only knowledge editing. A saved draft never replaces the live projection."""
import hashlib
import json
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import personas, timeutil as tu
from ..database import get_db
from ..deps import require_admin
from ..emotion import rule_engine
from ..models import AgentTraceLog as Trace, KnowledgeArticle as Article, KnowledgeRevision as Revision, Message, User
from ..services.tracer import NODE_KNOWLEDGE
from ..services import dialogue_engine, knowledge_retrieval

router = APIRouter(prefix="/knowledge", dependencies=[Depends(require_admin)])
CATEGORIES = ["情绪认知", "减压练习", "焦虑应对", "抑郁陪伴", "睡眠作息", "危机求助"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Scene(Strict):
    triggers: str = Field("", max_length=400)
    excludes: str = Field("", max_length=300)
    example: str = Field("", max_length=300)
    caution: str = Field("", max_length=300)


class Document(Strict):
    kind: Literal["article", "scene"] = "article"
    title: str = Field(max_length=120)
    category: str = Field(max_length=32)
    tags: str = Field("", max_length=200)
    summary: str = Field("", max_length=300)
    content: str
    source: str = Field("", max_length=200)
    source_url: str = Field("", max_length=500)
    read_minutes: int = Field(3, ge=1, le=120)
    scene: Scene | None = None


class ImportItem(Document):
    stable_key: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{1,79}$")


class Batch(Strict):
    items: list[ImportItem] = Field(min_length=1, max_length=100)
    token: str | None = None


class Transition(Strict):
    revision: int = Field(ge=1)
    action: Literal["publish", "disable", "restore"]
    number: int | None = None


class Search(Strict):
    message: str = Field(min_length=1, max_length=400)
    persona_id: str = "nuan"
    draft_id: int | None = None


def validate(doc, publish=False):
    for key, label in (("title", "标题"), ("category", "分类"), ("content", "正文")):
        if not getattr(doc, key):
            raise HTTPException(400, f"{label}不能为空")
    if doc.source_url:
        try:
            url = HttpUrl(doc.source_url)
        except ValidationError:
            raise HTTPException(400, "请填写有效的 HTTP 或 HTTPS 来源链接")
        if url.username or url.password or not doc.source_url.startswith(("https://", "http://")):
            raise HTTPException(400, "来源链接不能含登录信息，且须以 http:// 或 https:// 开头")
    if publish and not doc.source:
        raise HTTPException(400, "启用前请核对并填写参考来源")
    if doc.kind == "scene":
        if not doc.scene or not knowledge_retrieval.phrases(doc.scene.triggers):
            raise HTTPException(400, "场景卡至少需要一个两字以上的触发词")
        if publish:
            if (not doc.source_url or not all(doc.scene.model_dump().values())
                    or not knowledge_retrieval.phrases(doc.scene.excludes)):
                raise HTTPException(400, "启用场景卡需要来源链接、排除词、示例和提醒")
            if not knowledge_retrieval.scene_text(doc.content, doc.scene.model_dump()):
                raise HTTPException(400, "做法、示例与提醒合计超过 420 字，请精简后再启用")
    elif doc.scene:
        raise HTTPException(400, "长文不接受场景卡字段")
    return doc.model_dump(include=set(Document.model_fields))


def stable(a):
    return a.stable_key or f"legacy-{a.id}"


def live(a):
    return dict(kind=a.kind, title=a.title, category=a.category or "", tags=a.tags or "",
                summary=a.summary or "", content=a.content or "", source=a.source or "",
                source_url=a.source_url or "", read_minutes=a.read_minutes or 3,
                scene=json.loads(a.scene) if a.scene else None)


def current(a):
    return json.loads(a.pending) if a.pending else live(a)


def project(a, data):
    for field in Document.model_fields:
        value = data[field]
        if field == "scene" and value:
            value = json.dumps(value, ensure_ascii=False)
        setattr(a, field, value)
    return a


def status(a):
    return "draft" if a.pending else "published" if a.live_revision else "disabled"


def row(a, detail=False):
    data = current(a)
    if not detail:
        data["content_chars"] = len(data.pop("content"))
        data["tags"] = [t.strip() for t in data["tags"].replace("，", ",").split(",") if t.strip()]
        data.pop("scene")
    return dict(**data, id=a.id, revision=a.revision, live_revision=a.live_revision,
                status=status(a), stable_key=stable(a), views=a.views or 0,
                created_at=tu.as_utc(a.created_at).isoformat() if a.created_at else None)


def get(db, article_id, *, lock=False, expected=None):
    query = db.query(Article).filter_by(id=article_id)
    a = (query.with_for_update() if lock else query).first()
    if not a:
        raise HTTPException(404, "内容不存在")
    if expected is not None and expected != a.revision:
        raise HTTPException(409, "版本已变动，请重新打开后核对")
    return a


def snapshot(db, a, action, actor):
    db.add(Revision(article_id=a.id, number=a.revision, stable_key=stable(a),
                    payload=json.dumps(current(a), ensure_ascii=False), action=action, actor_id=actor))


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "版本或标识已变动，请刷新后重试")


def create(db, data, actor, key=None):
    a = project(Article(stable_key=key or uuid.uuid4().hex, live_revision=0), data)
    a.pending = json.dumps(data, ensure_ascii=False)
    db.add(a)
    db.flush([a])
    snapshot(db, a, "draft", actor)
    return a


def advance(db, a, action, actor, draft=None):
    # Capture legacy articles lazily, before their first change.
    if not a.stable_key:
        snapshot(db, a, "legacy", None)
        a.stable_key = stable(a)
    a.revision += 1
    if action == "publish":
        if not a.pending:
            raise HTTPException(400, "请先保存待审核草稿")
        data = validate(Document.model_validate(current(a)), publish=True)
        project(a, data)
        a.pending = None
        a.live_revision = a.revision
    elif action == "disable":
        if not a.live_revision:
            raise HTTPException(400, "当前没有启用版本")
        a.live_revision = 0
    else:
        a.pending = json.dumps(draft, ensure_ascii=False)
    snapshot(db, a, action, actor)
    commit(db)
    return {"ok": True, **row(a, True)}


@router.get("")
def overview(category: str = "", q: str = "", kind: str = "", state: str = "",
             page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=50),
             db: Session = Depends(get_db)):
    # Filter on the newest draft metadata, not a potentially different public title.
    entries = db.query(Article).order_by(Article.id.desc()).all()
    rows = [row(a) for a in entries]
    bodies = {a.id: current(a)["content"] for a in entries} if q.strip() else {}
    counts = Counter(r["category"] for r in rows)
    cats = CATEGORIES + sorted(set(counts) - set(CATEGORIES))
    term = q.strip().casefold()
    items = [r for r in rows if (not kind or kind == r["kind"])
             and (not state or state == r["status"] or (state == "published" and r["live_revision"]))
             and (not category or category == r["category"])
             and (not term or term in " ".join([r["title"], r["summary"], r["stable_key"], bodies[r["id"]], *r["tags"]]).casefold())]
    return {"total": len(items), "items": items[(page-1)*page_size:page*page_size],
            "categories": [{"name": name, "count": counts[name]} for name in cats],
            "summary": {"total_articles": len(rows), "total_categories": len(counts),
                        "total_views": sum(r["views"] for r in rows),
                        "avg_read_minutes": round(sum(r["read_minutes"] for r in rows)/max(len(rows), 1), 1),
                        "live": sum(bool(r["live_revision"]) for r in rows),
                        "scenes": sum(r["kind"] == "scene" for r in rows),
                        "drafts": sum(r["status"] == "draft" for r in rows)}}


@router.get("/insights")
def insights(days: int = Query(7, ge=1, le=30), db: Session = Depends(get_db)):
    """Rolling window of completed chat turns. Exclude deleted replies and dry runs."""
    now = datetime.now(timezone.utc)
    fields = (Trace.kb_status, Trace.kb_topic, Trace.kb_article_id, Trace.kb_revision, Trace.kb_vote)
    rows = (db.query(*fields, func.count(Trace.id))
            .join(Message, (Trace.message_id == Message.id) & (Trace.trace_id == Message.trace_id))
            .filter(Trace.node_key == NODE_KNOWLEDGE[0], Trace.result == 1,
                    Trace.created_at.between(now - timedelta(days=days), now),
                    Trace.kb_status.in_(("hit", "miss", "skip")))
            .group_by(*fields))
    totals = Counter(hit=0, miss=0, skip=0, relevant=0, irrelevant=0)
    topics, references = defaultdict(Counter), defaultdict(Counter)
    for state, topic, aid, rev, vote, count in rows:
        totals[state] += count
        if state == "skip":
            continue
        bucket = topics[topic or "其他"]
        bucket[state] += count
        if state == "hit" and aid and rev:
            ref = references[aid, rev]
            ref["hit"] += count
            if vote in ("relevant", "irrelevant"):
                for group in (totals, bucket, ref):
                    group[vote] += count

    topic_rows = [dict(topic=name, hit=c["hit"], miss=c["miss"],
                       irrelevant=c["irrelevant"], relevant=c["relevant"])
                  for name, c in topics.items()]
    topic_rows.sort(key=lambda r: (-r["miss"], -r["irrelevant"], -r["hit"], r["topic"]))
    titles = {row.id: row.title for row in db.query(Article.id, Article.title)} if references else {}
    reference_rows = [dict(id=aid, title=titles[aid], revision=rev, hit=c["hit"],
                           relevant=c["relevant"], irrelevant=c["irrelevant"])
                      for (aid, rev), c in references.items() if aid in titles]
    reference_rows.sort(key=lambda r: (-r["irrelevant"], -r["hit"], r["id"], -r["revision"]))
    return dict(days=days, totals=totals, topics=topic_rows, references=reference_rows[:10])


@router.post("/search")
def search(data: Search, db: Session = Depends(get_db)):
    p = personas.get(data.persona_id)
    if not p:
        raise HTTPException(404, "角色不存在")
    try:
        plan = dialogue_engine.preview(p["id"], p["rhythm"], [data.message])["results"][0]
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    draft = None
    if data.draft_id:
        a = get(db, data.draft_id)
        if not a.pending:
            raise HTTPException(409, "没有待试搜的草稿")
        draft = project(Article(id=a.id, revision=a.revision, live_revision=a.revision), current(a))
    if not plan["kb"]:
        result = knowledge_retrieval.empty_result("本轮对话决策跳过知识库")
    else:
        emotion = rule_engine.analyze(data.message)
        result = knowledge_retrieval.retrieve(db, emotion["emotion_type"], "求助",
                                               message=data.message, preview=draft)
    result.pop("prompt")
    return {**result, "behavior": plan["behavior"], "draft_id": data.draft_id}


@router.post("/import")
def import_items(data: Batch, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    existing = db.query(Article).all()
    by_key = {stable(a): a for a in existing}
    titles = {name.casefold() for a in existing for name in (a.title, current(a)["title"])}
    counts = Counter(i.stable_key for i in data.items)
    names = Counter(i.title.casefold() for i in data.items)
    report, additions = [], []
    for item in data.items:
        doc = validate(item)
        key = item.stable_key
        a = by_key.get(key)
        if counts[key] > 1 or names[item.title.casefold()] > 1:
            outcome = "conflict"
        elif a:
            outcome = "skip" if current(a) == doc else "conflict"
        elif key.startswith("legacy-") or item.title.casefold() in titles:
            outcome = "conflict"
        else:
            outcome = "add"
            additions.append((key, doc))
        report.append(dict(stable_key=key, title=item.title, outcome=outcome))
    token = hashlib.sha256(json.dumps([data.model_dump(exclude={"token"}), report],
                                     sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if data.token is not None:
        if data.token != token:
            raise HTTPException(409, "预览已变动，请重新预览")
        for key, doc in additions:
            create(db, doc, admin.id, key)
        commit(db)
    return {"items": report, "token": token, "applied": len(additions) if data.token else 0}


@router.get("/{article_id}")
def detail(article_id: int, db: Session = Depends(get_db)):
    return row(get(db, article_id), True)


@router.get("/{article_id}/history")
def history(article_id: int, db: Session = Depends(get_db)):
    a = get(db, article_id)
    items = [dict(number=r.number, action=r.action, actor_id=r.actor_id,
                  created_at=tu.as_utc(r.created_at).isoformat(), document=json.loads(r.payload))
             for r in db.query(Revision).filter_by(article_id=a.id).order_by(Revision.number.desc())]
    if not items:
        items = [dict(number=1, action="legacy", document=live(a))]
    return {"items": items}


@router.post("")
def create_draft(data: Document, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    a = create(db, validate(data), admin.id)
    commit(db)
    return {"ok": True, **row(a, True)}


@router.put("/{article_id}")
def save_draft(article_id: int, data: dict, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    expected = data.pop("revision", None)
    a = get(db, article_id, lock=True, expected=expected)
    if not data:
        raise HTTPException(400, "没有需要更新的字段")
    if expected is None:
        raise HTTPException(409, "请带上当前版本号再保存")
    try:
        doc = Document.model_validate({**current(a), **data})
    except ValidationError as exc:
        raise HTTPException(422, str(exc.errors()[0]["msg"]))
    if doc.kind != a.kind:
        raise HTTPException(400, "不能更改内容类型")
    return advance(db, a, "draft", admin.id, validate(doc))


@router.post("/{article_id}/review")
def review(article_id: int, data: Transition, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    a = get(db, article_id, lock=True, expected=data.revision)
    draft = None
    if data.action == "restore":
        previous = db.get(Revision, (a.id, data.number)) if data.number else None
        if not previous:
            raise HTTPException(404, "历史版本不存在")
        draft = json.loads(previous.payload)
    return advance(db, a, data.action, admin.id, draft)


@router.delete("/{article_id}")
def delete(article_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    a = get(db, article_id, lock=True)
    if a.live_revision or db.query(Revision).filter_by(article_id=a.id, action="publish").first():
        raise HTTPException(409, "已有发布记录，请使用停用以保留历史")
    if db.query(Revision).filter_by(article_id=a.id, action="legacy").first():
        raise HTTPException(409, "存量文章请使用停用")
    db.query(Revision).filter_by(article_id=a.id).delete()
    db.delete(a)
    commit(db)
    return {"ok": True, "remaining": db.query(func.count(Article.id)).scalar()}
