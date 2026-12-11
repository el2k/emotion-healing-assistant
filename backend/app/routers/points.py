# -*- coding: utf-8 -*-
"""积分路由：余额、每日领取、流水、统一增减入口。

并发安全：
- 消耗/充值用「UPDATE ... WHERE 余额满足条件」的条件更新保证不超扣；
- 每日签到以 users.claimed_on（展示时区日期）做条件更新，天然幂等，
  并发双击/双端同时领取只会成功一次。
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import PointsLedger, User
from ..timeutil import today_local

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/points", tags=["points"])

DAILY_CLAIM = 100          # 每日可领积分
CHAT_COST = 2              # 每条消息消耗


def add_points(db: Session, user: User, delta: int, reason: str, note: str = "") -> int:
    """统一入口：变更积分并记录流水（delta 为负等价于 try_consume）。"""
    if delta < 0:
        try_consume(db, user, -delta, reason, note)
        return user.points or 0
    user.points = (user.points or 0) + delta
    db.add(PointsLedger(user_id=user.id, delta=delta, balance=user.points,
                        reason=reason, note=note))
    db.commit()
    return user.points


def try_consume(db: Session, user: User, cost: int, reason: str, note: str = "") -> bool:
    """消耗积分；不足时返回 False（不产生流水）。条件更新防并发超扣。"""
    if (user.points or 0) < cost:
        return False
    updated = (db.query(User)
               .filter(User.id == user.id, User.points >= cost)
               .update({User.points: User.points - cost}, synchronize_session=False))
    if not updated:
        db.rollback()
        return False
    db.flush()
    db.refresh(user)                     # 取回扣减后的真实余额
    db.add(PointsLedger(user_id=user.id, delta=-cost, balance=user.points,
                        reason=reason, note=note))
    db.commit()
    return True


def refund_points(user_id: int, amount: int, note: str = "") -> None:
    """退还预扣的积分（消息处理失败时调用）。用独立会话，不依赖请求会话。"""
    from ..database import SessionLocal
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return
        user.points = (user.points or 0) + amount
        db.add(PointsLedger(user_id=user_id, delta=amount, balance=user.points,
                            reason="refund", note=note or "失败退还"))
        db.commit()
    finally:
        db.close()


class ClaimOut(BaseModel):
    balance: int
    delta: int
    message: str


@router.get("/me")
def my_points(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (db.query(PointsLedger).filter(PointsLedger.user_id == user.id)
            .order_by(PointsLedger.created_at.desc()).limit(20).all())
    return {
        "balance": user.points or 0,
        "claimed_today": user.claimed_on == today_local().isoformat(),
        "daily_amount": DAILY_CLAIM,
        "chat_cost": CHAT_COST,
        "history": [{
            "delta": r.delta, "reason": r.reason, "note": r.note,
            "balance": r.balance,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in rows],
    }


@router.post("/claim", response_model=ClaimOut)
def claim(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """每日领取。条件更新（claimed_on 仍为旧值才生效）保证并发下只成功一次。"""
    today = today_local().isoformat()
    updated = (db.query(User)
               .filter(User.id == user.id, User.claimed_on != today)
               .update({User.claimed_on: today,
                        User.points: (User.points or 0) + DAILY_CLAIM},
                       synchronize_session=False))
    if not updated:
        raise HTTPException(409, "今天已经领取过啦，明天再来～")
    db.flush()
    db.refresh(user)                     # 领取后的真实余额
    db.add(PointsLedger(user_id=user.id, delta=DAILY_CLAIM, balance=user.points,
                        reason="daily_claim", note="每日签到"))
    db.commit()
    return {"balance": user.points, "delta": DAILY_CLAIM,
            "message": f"领取成功，+{DAILY_CLAIM} 积分！"}
