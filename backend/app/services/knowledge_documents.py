"""Shared validation and projections for the editor and versioned knowledge snapshots."""
import json

from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError

from ..models import KnowledgeRevision as Revision
from . import knowledge_retrieval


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


def snapshot(db, a, action, actor):
    db.add(Revision(article_id=a.id, number=a.revision, stable_key=stable(a),
                    payload=json.dumps(current(a), ensure_ascii=False), action=action, actor_id=actor))
