# -*- coding: utf-8 -*-
"""时间工具：库内一律存 UTC，「今天 / 按天统计 / 时段」按展示时区切分。

后端容器与多数服务器的系统时区是 UTC。如果直接拿 UTC 日界当「今天」，东八区用户
在 0~8 点产生的数据会落到前一天——今日小结、每日签到、连续记录、热力图、后台按天
趋势全部会错位。所有涉及「哪一天 / 几点」的逻辑都应经由这里，而不是直接 `datetime.now()`。
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import Date, cast, func, literal_column

from .config import settings
from .database import engine

logger = logging.getLogger(__name__)

UTC = timezone.utc
_FIXED_OFFSET = re.compile(r"^(?:UTC)?([+-])(\d{1,2})(?::?(\d{2}))?$")
_tz_cache: dict[str, ZoneInfo] = {}


def display_tz() -> ZoneInfo:
    """展示时区（DISPLAY_TIMEZONE）：IANA 名称或固定偏移（如 +08:00）；非法时回退 UTC。"""
    name = settings.DISPLAY_TIMEZONE
    tz = _tz_cache.get(name)
    if tz is None:
        try:
            tz = ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            m = _FIXED_OFFSET.match(name)
            if m:
                sign = -1 if m.group(1) == "-" else 1
                delta = timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0))
                tz = timezone(sign * delta)
            else:
                logger.warning("DISPLAY_TIMEZONE=%r 不是合法时区，已回退 UTC", name)
                tz = UTC
        _tz_cache[name] = tz
    return tz


# ---------- Python 侧 ----------

def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(dt: datetime | None) -> datetime | None:
    """统一成 aware UTC：SQLite 取出的 naive 时间按 UTC 解释，PG 取出的 aware 时间直接换算。"""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def to_local(dt: datetime | None) -> datetime | None:
    dt = as_utc(dt)
    return dt.astimezone(display_tz()) if dt else None


def now_local() -> datetime:
    return datetime.now(display_tz())


def today_local() -> date:
    return now_local().date()


def day_start_utc(day: date) -> datetime:
    """本地某天 00:00 对应的 UTC 时刻（用作查询下界）。"""
    return datetime(day.year, day.month, day.day, tzinfo=display_tz()).astimezone(UTC)


def days_window_start_utc(days: int) -> datetime:
    """最近 N 天（含今天）的起点：N-1 天前的本地零点。"""
    return day_start_utc(today_local() - timedelta(days=max(days, 1) - 1))


def local_date_str(dt: datetime | None) -> str:
    local = to_local(dt)
    return local.strftime("%Y-%m-%d") if local else ""


def local_time_str(dt: datetime | None, fmt: str = "%m-%d %H:%M") -> str:
    local = to_local(dt)
    return local.strftime(fmt) if local else ""


def local_hour(dt: datetime | None) -> int | None:
    local = to_local(dt)
    return local.hour if local else None


# ---------- SQL 侧：把 UTC 时间列按展示时区换算后取「日期」 ----------

def _utc_offset_minutes() -> int:
    return int(display_tz().utcoffset(datetime.now(UTC)).total_seconds() // 60)


if engine.dialect.name == "postgresql":
    # 时区渲染为 SQL 字面量（literal_column，非绑定参数）：否则 SELECT 与 GROUP BY
    # 编译出不同参数索引（$1/$2），PG 按表达式树匹配判为不相等 → GroupingError。
    # 单引号转义防注入（DISPLAY_TIMEZONE 来自可信配置）。
    _TZ_LITERAL = literal_column("'" + settings.DISPLAY_TIMEZONE.replace("'", "''") + "'")

    def local_date(col):
        # timezone(zone, timestamptz) → 该时区本地 timestamp，再取 date（自动处理夏令时）
        return cast(func.timezone(_TZ_LITERAL, col), Date)
else:
    _OFFSET_MIN = _utc_offset_minutes()

    def local_date(col):
        if _OFFSET_MIN:
            return func.date(col, f"{_OFFSET_MIN:+d} minutes")
        return func.date(col)


def is_same_local_day(dt: datetime | None, day: date) -> bool:
    return local_date_str(dt) == day.isoformat()
