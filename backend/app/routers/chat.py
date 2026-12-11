# -*- coding: utf-8 -*-
"""聊天路由：会话、消息（含流式 SSE）、模型选择、图片上传。"""
import asyncio
import json
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user
from ..models import ChatSession, User
from ..schemas import MessageIn, SessionCreateIn, SessionRenameIn
from ..services import chat_service, llm_models
from .. import personas

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])

UPLOAD_DIR = Path(settings.UPLOAD_DIR)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
_ALLOWED = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
# 允许的图片魔数（前几个字节）；防止把可执行文件/HTML 改名成 .png 上传
_MAGIC = (b"\x89PNG\r\n\x1a\n",      # png
          b"\xff\xd8\xff",           # jpg
          b"RIFF",                   # webp（RIFF....WEBP）
          b"GIF8")                   # gif


def _check_image(data: bytes, ext: str) -> None:
    if ext == ".webp":
        if not (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
            raise HTTPException(400, "文件内容不是有效的图片")
    elif not data.startswith(_MAGIC[:1] + _MAGIC[1:3] + _MAGIC[3:4]) and not data.startswith(_MAGIC[0]) \
            and not data.startswith(_MAGIC[1]) and not data.startswith(_MAGIC[3]):
        raise HTTPException(400, "文件内容不是有效的图片")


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
    from ..services.tracer import trace_to_dict
    from ..models import AgentTraceLog

    row = (db.query(AgentTraceLog)
           .filter(AgentTraceLog.trace_id == trace_id).first())
    if not row or (row.user_id != user.id and user.role != "admin"):
        raise HTTPException(404, "轨迹不存在或已过期（刚发送的消息可能尚未落库，稍候重试）")
    data = trace_to_dict(trace_id)
    if not data:
        raise HTTPException(404, "轨迹不存在")
    # 普通用户隐藏 user_id 维度，仅保留链路内容
    data.pop("user_id", None)
    return data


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
    s.title = data.title.strip()
    db.commit()
    return {"id": s.id, "title": s.title}


@router.post("/upload")
async def upload(file: UploadFile = File(...), user: User = Depends(get_current_user)):
    """上传聊天图片：白名单扩展名 + 魔数校验 + UUID 重命名（流式写盘，不整包读入内存）。"""
    ext = Path(file.filename or "").suffix.lower()
    if ext not in _ALLOWED:
        raise HTTPException(400, "仅支持 png/jpg/jpeg/webp/gif 图片")
    name = f"{uuid.uuid4().hex}{ext}"
    target = UPLOAD_DIR / name
    size = 0
    try:
        with target.open("wb") as out:
            first = True
            while True:
                chunk = await file.read(1024 * 512)
                if not chunk:
                    break
                size += len(chunk)
                if size > 8 * 1024 * 1024:
                    raise HTTPException(400, "图片不能超过 8MB")
                if first:
                    if ext == ".webp":
                        if not (chunk[:4] == b"RIFF" and len(chunk) > 12 and chunk[8:12] == b"WEBP"):
                            raise HTTPException(400, "文件内容不是有效的图片")
                    elif not any(chunk.startswith(m) for m in _MAGIC):
                        raise HTTPException(400, "文件内容不是有效的图片")
                    first = False
                out.write(chunk)
    except HTTPException:
        target.unlink(missing_ok=True)
        raise
    except Exception:
        target.unlink(missing_ok=True)
        logger.exception("聊天图片上传写盘失败")
        raise HTTPException(500, "上传失败，请重试")
    if size == 0:
        target.unlink(missing_ok=True)
        raise HTTPException(400, "文件为空")
    return {"url": f"/uploads/{name}"}


def _consume_points(db: Session, user: User, session_id: int) -> None:
    """发送消息预扣积分（每条 CHAT_COST 分）；余额不足抛 402。"""
    from .points import try_consume, CHAT_COST
    if not try_consume(db, user, CHAT_COST, "chat", note=f"会话 {session_id}"):
        raise HTTPException(402, f"积分不足（当前 {user.points or 0}），"
                                 "请在「个人信息」页领取每日 100 免费积分后再聊～")


@router.post("/sessions/{session_id}/messages")
async def send(session_id: int, data: MessageIn,
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _own_session(db, user, session_id)
    if not data.content.strip() and not data.image_url:
        raise HTTPException(400, "消息内容不能为空")
    uid = user.id
    model = llm_models.resolve_model(db, data.model, user.llm_model)
    from .points import CHAT_COST, refund_points
    _consume_points(db, user, session_id)
    try:
        return await chat_service.send_user_message(
            db, uid, session_id, data.content, data.msg_type, data.image_url,
            model=model)
    except Exception:
        # 管线失败：退还预扣积分，异常继续上抛（由全局错误中间件兜底成 500）
        try:
            refund_points(uid, CHAT_COST, note=f"会话 {session_id} 失败退还")
        except Exception:  # noqa: BLE001
            logger.exception("退还积分失败 user=%s", uid)
        raise


# ============================================================
# 流式端点（SSE）：逐字返回回复，降低首字延迟
# ============================================================
@router.post("/sessions/{session_id}/messages/stream")
async def send_stream(session_id: int, data: MessageIn,
                      user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    """流式发送消息。返回 SSE（Server-Sent Events）。

    事件流：
      data: {"type":"meta", ...}\n\n        情绪/意图/轨迹/行动卡片（先行下发）
      data: {"type":"chunk", "content":"..."}\n\n   逐字片段（多个）
      data: {"type":"done", ...}\n\n        完整回复 + trace_id
      data: {"type":"error", "message":"..."}\n\n  管线异常（前端提示重试）
    """
    _own_session(db, user, session_id)
    if not data.content.strip() and not data.image_url:
        raise HTTPException(400, "消息内容不能为空")

    uid = user.id
    stream_model = llm_models.resolve_model(db, data.model, user.llm_model)
    from .points import try_consume, CHAT_COST, refund_points
    if not try_consume(db, user, CHAT_COST, "chat", note=f"会话 {session_id}"):
        raise HTTPException(402, f"积分不足（当前 {user.points or 0}），"
                                 "请在「个人信息」页领取每日 100 免费积分后再聊～")

    async def event_stream():
        """SSE 生成器：后台任务跑统一管线，事件经队列转发（真正的逐字流式）。"""
        queue: asyncio.Queue = asyncio.Queue()
        _SENTINEL = object()

        async def emit(event: dict) -> None:
            await queue.put(event)

        async def runner():
            try:
                # 管线内部需要独立会话：请求作用域的 db 在生成器执行时可能已关闭
                from ..database import SessionLocal
                pipeline_db = SessionLocal()
                try:
                    result = await chat_service.run_pipeline(
                        pipeline_db, uid, session_id, data.content,
                        data.msg_type, data.image_url, model=stream_model,
                        emit=emit)
                finally:
                    pipeline_db.close()
                await queue.put({"type": "done",
                                 "reply": result["reply"],
                                 "user_message_id": result["user_message"]["id"],
                                 "reply_source": result["reply_source"],
                                 "degraded": result["degraded"],
                                 "trace_id": result["trace_id"]})
            except Exception as exc:  # noqa: BLE001  任何失败都要让前端收到 error 事件
                logger.exception("流式消息处理失败 user=%s session=%s", uid, session_id)
                try:
                    refund_points(uid, CHAT_COST, note=f"会话 {session_id} 失败退还")
                except Exception:  # noqa: BLE001
                    logger.exception("退还积分失败 user=%s", uid)
                await queue.put({"type": "error", "message": "回复生成失败，积分已退还，请重试"})
            finally:
                await queue.put(_SENTINEL)

        task = asyncio.create_task(runner())
        try:
            while True:
                item = await queue.get()
                if item is _SENTINEL:
                    break
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        finally:
            task.cancel()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
