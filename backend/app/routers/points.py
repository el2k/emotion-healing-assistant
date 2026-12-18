# -*- coding: utf-8 -*-
"""积分余额、每日领取和流水。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import PointsLedger, User
from ..timeutil import today_local

from ..services.points_service import CHAT_COST, DAILY_CLAIM, change_balance

router = APIRouter(prefix="/api/points", tags=["points"])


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
    balance = change_balance(db, user.id, DAILY_CLAIM, "daily_claim", "每日签到",
                             claim_date=today_local().isoformat())
    if balance is None:
        raise HTTPException(409, "今天已经领取过啦，明天再来～")
    db.commit()
    return {"balance": balance, "delta": DAILY_CLAIM,
            "message": f"领取成功，+{DAILY_CLAIM} 积分！"}
