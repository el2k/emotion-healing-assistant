# -*- coding: utf-8 -*-
"""聊天路由：会话、消息（含流式 SSE）、模型选择、图片上传。"""
import asyncio
import json
import logging
from typing import Literal
from contextlib import suppress

from anyio import CancelScope

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import SessionLocal, get_db
from ..deps import get_current_user
from ..models import AgentTraceLog, ChatSession, User
from ..schemas import MessageIn, SessionCreateIn, SessionRenameIn
from ..services import chat_service, llm_models, persona_memory_service, role_preferences
from ..services.media_service import save_upload
from ..services.points_service import CHAT_COST
from ..services.tracer import serialize_trace
from .. import personas

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])

class SelectModelIn(BaseModel):
    model: str = Field(..., min_length=1, max_length=64)


# ============================================================
# Agent 链路轨迹（透明化：让用户看到 LLM 每一步做了什么）
# ============================================================
@router.get("/trace/{trace_id}")
def get_trace(trace_id: str, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    """查看某条回复的完整处理链路（节点/耗时/入参/出参/模型与 tokens）。

    仅限自己的链路；轨迹落库为异步，刚发完消息可能需稍等片刻。
    """
    query = db.query(AgentTraceLog).filter(AgentTraceLog.trace_id == trace_id)
    if user.role != "admin":
        query = query.filter(AgentTraceLog.user_id == user.id)
    rows = query.order_by(AgentTraceLog.execution_order).all()
    if not rows:
        raise HTTPException(404, "轨迹不存在或已过期（刚发送的消息可能尚未落库，稍候重试）")
    data = serialize_trace(rows)
    node = next((r for r in rows if r.kb_status == "hit" and r.user_id == user.id
                 and r.kb_article_id is not None and r.kb_revision is not None), None)
    if node:
        data["knowledge_feedback"] = {"vote": node.kb_vote}
    return data


class KnowledgeFeedback(BaseModel):
    vote: Literal["relevant", "irrelevant"] | None


@router.put("/trace/{trace_id}/knowledge-feedback")
def rate_knowledge(trace_id: str, data: KnowledgeFeedback,
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Only the owner can rate a specific reference. Null withdraws the vote."""
    from ..models import Message
    from ..services.tracer import NODE_KNOWLEDGE
    node = (db.query(AgentTraceLog)
            .join(Message, (Message.id == AgentTraceLog.message_id) &
                  (Message.trace_id == AgentTraceLog.trace_id))
            .filter(AgentTraceLog.trace_id == trace_id, AgentTraceLog.user_id == user.id,
                    AgentTraceLog.node_key == NODE_KNOWLEDGE[0], AgentTraceLog.result == 1,
                    AgentTraceLog.kb_status == "hit", AgentTraceLog.kb_article_id.isnot(None),
                    AgentTraceLog.kb_revision.isnot(None))
            .with_for_update(of=AgentTraceLog).first())
    if node is None:
        raise HTTPException(404, "没有可评价的参考资料")
    node.kb_vote = data.vote
    db.commit()
    return {"vote": data.vote}


@router.post("/model")
def select_model(data: SelectModelIn, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """保存用户偏好的模型（仅限启用中的模型）。"""
    if not llm_models.get_enabled(db, data.model):
        raise HTTPException(400, "该模型不存在或未启用")
    user.llm_model = data.model
    db.commit()
    return {"current": data.model}


@router.get("/models")
def models_list(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """可选模型列表 + 当前选中（请求偏好 → 用户偏好 → 默认）。"""
    rows = llm_models.list_enabled(db)
    current = llm_models.resolve_model(db, None, user.llm_model)
    return {
        "enabled": llm_models.llm_configured(),
        "current": current,
        "models": [
            {"id": m.model_id, "name": m.display_name or m.model_id,
             "description": m.description or "",
             "is_default": bool(m.is_default)}
            for m in rows
        ],
    }


def _own_session(db: Session, user: User, session_id: int):
    s = db.query(ChatSession).filter(
        ChatSession.id == session_id, ChatSession.user_id == user.id).first()
    if not s:
        raise HTTPException(status_code=404, detail="会话不存在")
    return s


def _persona_counts(db: Session) -> dict:
    rows = (db.query(ChatSession.persona_id, func.count(ChatSession.id))
            .group_by(ChatSession.persona_id).all())
    return {pid or "nuan": c for pid, c in rows}


@router.get("/personas")
def personas_list(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    counts = _persona_counts(db)
    data = personas.list_personas()
    for p in data:
        p["chat_count"] = counts.get(p["id"], 0)
    return data


@router.get("/personas/popular")
def personas_popular(limit: int = Query(8, ge=1, le=20),
                     user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    counts = _persona_counts(db)
    data = personas.list_personas()
    for p in data:
        p["chat_count"] = counts.get(p["id"], 0)
    data.sort(key=lambda x: (-x["chat_count"], x["name"]))
    return data[:limit]


@router.get("/persona-events")
def persona_events(persona_id: str = Query(..., min_length=1, max_length=32),
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """当前用户在某一角色下的有效共同经历，供核对与删除。"""
    return {"items": persona_memory_service.list_events(db, user.id, persona_id),
            "can_save_preferences": role_preferences.enabled(persona_id, write=True)}


@router.delete("/persona-events/{event_id}")
def delete_persona_event(event_id: str, user: User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    if not persona_memory_service.delete_event(db, user.id, event_id):
        raise HTTPException(404, "记忆事件不存在")
    db.commit()
    return {"ok": True}


@router.post("/sessions")
def create_session(data: SessionCreateIn, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    s = chat_service.create_session(db, user.id, data.title, data.persona_id)
    return {"id": s.id, "title": s.title, "persona_id": s.persona_id}


@router.get("/sessions")
def sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return chat_service.list_sessions(db, user.id)


@router.get("/sessions/{session_id}/messages")
def messages(session_id: int, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    _own_session(db, user, session_id)
    return chat_service.list_messages(db, session_id)


@router.delete("/sessions/{session_id}")
def delete(session_id: int, user: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    _own_session(db, user, session_id)
    chat_service.delete_session(db, session_id)
    return {"ok": True}


@router.put("/sessions/{session_id}")
def rename_session(session_id: int, data: SessionRenameIn,
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = _own_session(db, user, session_id)
    title = data.title.strip()
    if not title:
        raise HTTPException(400, "会话名称不能为空")
    s.title = title
    db.commit()
    return {"id": s.id, "title": s.title}


@router.post("/upload")
def upload(file: UploadFile = File(...), user: User = Depends(get_current_user)):
    return {"url": save_upload(file)["url"]}


_POINTS_ERROR = "积分不足，请在「个人信息」页领取每日积分后再聊～"


def _prepare_message(db: Session, user: User, session_id: int, data: MessageIn):
    _own_session(db, user, session_id)
    if not data.content.strip() and not (data.msg_type == "image" and data.image_url):
        raise HTTPException(400, "消息内容不能为空")
    if (user.points or 0) < CHAT_COST:
        raise HTTPException(402, _POINTS_ERROR)
    uid = user.id
    model = llm_models.resolve_model(db, data.model, user.llm_model)
    db.rollback()
    return uid, model


async def _process_message(db: Session, uid: int, session_id: int, data: MessageIn,
                           model: str | None, emit=None) -> dict:
    try:
        return await chat_service.run_pipeline(
            db, uid, session_id, data.content, data.msg_type, data.image_url,
            model=model, emit=emit)
    except chat_service.InsufficientPoints as exc:
        raise HTTPException(402, _POINTS_ERROR) from exc
    except chat_service.ConversationUnavailable as exc:
        raise HTTPException(404, "会话不存在") from exc


@router.post("/sessions/{session_id}/messages")
async def send(session_id: int, data: MessageIn,
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    uid, model = _prepare_message(db, user, session_id, data)
    return await _process_message(db, uid, session_id, data, model)


@router.post("/sessions/{session_id}/messages/stream")
async def send_stream(session_id: int, data: MessageIn,
                      user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    """通过 SSE 下发情绪、回复片段及最终的保存结果。"""
    uid, model = _prepare_message(db, user, session_id, data)

    async def event_stream():
        queue = asyncio.Queue(maxsize=16)

        async def runner():
            try:
                with SessionLocal() as pipeline_db:
                    result = await _process_message(pipeline_db, uid, session_id, data,
                                                    model, emit=queue.put)
                terminal = {"type": "done", "reply": result["reply"],
                            "user_message_id": result["user_message"]["id"],
                            "user_message": result["user_message"],
                            "reply_source": result["reply_source"],
                            "degraded": result["degraded"], "trace_id": result["trace_id"]}
            except HTTPException as exc:
                terminal = {"type": "error", "status": exc.status_code, "message": exc.detail}
            except Exception:
                logger.exception("流式消息处理失败 user=%s session=%s", uid, session_id)
                terminal = {"type": "error", "status": 500, "message": "回复生成失败，请重试"}
            await queue.put(terminal)

        task = asyncio.create_task(runner())
        try:
            while True:
                event = await queue.get()
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                if event["type"] in {"done", "error"}:
                    break
        finally:
            task.cancel()
            with CancelScope(shield=True), suppress(asyncio.CancelledError):
                await task

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
