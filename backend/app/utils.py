from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .config import settings

try:
    APP_TZ = ZoneInfo(settings.app_tz)
except ZoneInfoNotFoundError:  # Windows 未安装 tzdata 时的兜底（默认东八区）
    APP_TZ = timezone(timedelta(hours=8))


def utcnow() -> datetime:
    """返回不带时区信息的 UTC 时间，便于在 SQLite / MySQL 中统一存储。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def local_today() -> date:
    return datetime.now(APP_TZ).date()


def to_utc_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


def local_day_start_utc(offset_days: int = 0) -> datetime:
    day = local_today() + timedelta(days=offset_days)
    local_dt = datetime.combine(day, time.min, tzinfo=APP_TZ)
    return local_dt.astimezone(timezone.utc).replace(tzinfo=None)


def relative_day(offset: int) -> date:
    return local_today() + timedelta(days=offset)


def human_datetime(dt: datetime | None) -> str:
    if dt is None:
        return ""
    local = dt.replace(tzinfo=timezone.utc).astimezone(APP_TZ)
    return local.strftime("%Y-%m-%d %H:%M")
