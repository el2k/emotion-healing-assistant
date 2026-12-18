# -*- coding: utf-8 -*-
"""情绪档案路由（用户端）：长周期画像、每日小结、AI 洞察、个人校准。"""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import ChatSession, EmotionCalibration, EmotionRecord, Message, User
from ..schemas import CalibrateIn
from ..services import emotion_service

router = APIRouter(prefix="/api/emotion", tags=["emotion"])


@router.get("/profile")
def profile(days: int = Query(90, ge=1, le=3650),
            user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return emotion_service.long_term_profile(db, user.id, days)


@router.get("/daily")
def daily(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return emotion_service.daily_summary(db, user.id)


@router.get("/insight")
async def insight(days: int = Query(30, ge=1, le=3650),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return await emotion_service.insight(db, user.id, days)


@router.get("/calibration")
def calibration(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return emotion_service.calibration_stats(db, user.id)


@router.get("/persona-stats")
def persona_stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """角色陪伴 + 情绪的联动统计。"""
    return emotion_service.persona_breakdown(db, user.id)


@router.post("/calibrate")
def calibrate(data: CalibrateIn, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    """用户手动校准某条消息的情绪；同时回写情绪档案与校准历史。"""
    if data.emotion_type not in emotion_service.EMOTION_TYPES:
        raise HTTPException(400, "无效的情绪类型")

    msg = (db.query(Message)
           .join(ChatSession, ChatSession.id == Message.session_id)
           .filter(Message.id == data.message_id,
                   ChatSession.user_id == user.id,
                   Message.role == "user")
           .first())
    if not msg:
        raise HTTPException(404, "消息不存在")

    # 同一条消息反复校准：更新原记录而不是累加（否则偏好统计会被反复点击灌水）
    existing = (db.query(EmotionCalibration)
                .filter(EmotionCalibration.user_id == user.id,
                        EmotionCalibration.message_id == msg.id).first())
    original = (existing.original_emotion if existing else msg.emotion_type) or "中性"
    msg.emotion_type = data.emotion_type
    msg.emotion_source = "user_calibrated"

    # 回写最近的情绪档案记录
    rec = _record_for_message(db, user.id, msg, existing)
    if rec:
        rec.emotion_type = data.emotion_type
        rec.polarity = emotion_service.polarity_of(data.emotion_type)
        rec.source = "user_calibrated"

    if existing:
        existing.corrected_emotion = data.emotion_type
        if rec:
            existing.record_id = rec.id
    else:
        db.add(EmotionCalibration(
            user_id=user.id, message_id=msg.id,
            record_id=rec.id if rec else None,
            original_emotion=original,
            corrected_emotion=data.emotion_type,
            text=(msg.content or "")[:200],
        ))
    db.commit()

    return {
        "ok": True,
        "message_id": msg.id,
        "original": original,
        "corrected": data.emotion_type,
        "calibrated": original != data.emotion_type,
        "message": "已按你的感受校准，后续识别会更贴合你。",
    }


def _record_for_message(db: Session, user_id: int, msg: Message,
                        calibration: EmotionCalibration | None) -> EmotionRecord | None:
    query = db.query(EmotionRecord).filter(EmotionRecord.user_id == user_id,
                                           EmotionRecord.session_id == msg.session_id)
    record_id = msg.emotion_record_id or (calibration.record_id if calibration else None)
    if record_id is not None:
        return query.filter(EmotionRecord.id == record_id).first()

    # 旧消息没有直接关联。仅在时间和原话同时匹配且记录唯一时补齐。
    if msg.created_at is None:
        return None
    content = msg.content or ""
    trigger = content[:60] + "…" if len(content) > 60 else content
    window = timedelta(seconds=2)
    matches = query.filter(EmotionRecord.trigger == trigger,
                           EmotionRecord.created_at >= msg.created_at - window,
                           EmotionRecord.created_at <= msg.created_at + window).limit(2).all()
    if len(matches) == 1:
        msg.emotion_record_id = matches[0].id
        return matches[0]
    return None
