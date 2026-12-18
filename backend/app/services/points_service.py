"""积分余额和流水由同一个数据库事务写入。"""
from sqlalchemy import func, or_, update
from sqlalchemy.orm import Session

from ..models import PointsLedger, User

DAILY_CLAIM = 100
CHAT_COST = 2


def change_balance(db: Session, user_id: int, delta: int, reason: str,
                   note: str = "", *, claim_date: str | None = None) -> int | None:
    """原子增减积分并登记流水，由调用方决定何时提交。条件不满足时返回 None。"""
    current = func.coalesce(User.points, 0)
    statement = update(User).where(User.id == user_id).values(points=current + delta)
    if delta < 0:
        statement = statement.where(current >= -delta)
    if claim_date is not None:
        statement = statement.where(or_(User.claimed_on.is_(None), User.claimed_on != claim_date))
        statement = statement.values(claimed_on=claim_date)
    balance = db.execute(statement.returning(User.points),
                         execution_options={"synchronize_session": False}).scalar_one_or_none()
    if balance is not None:
        db.add(PointsLedger(user_id=user_id, delta=delta, balance=balance,
                            reason=reason, note=note))
    return balance
