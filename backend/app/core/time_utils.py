"""Calendar-day helpers shared by routines and streaks."""
from datetime import date, datetime
from zoneinfo import ZoneInfo


def today_in_timezone(timezone_name: str | None) -> date:
    """Today's date in the user's timezone; invalid names fall back to UTC."""
    try:
        tz = ZoneInfo(timezone_name or "UTC")
    except Exception:
        tz = ZoneInfo("UTC")
    return datetime.now(tz).date()
