from datetime import datetime, timedelta


def get_period_range(period: str) -> tuple[datetime, datetime]:
    """Return (start, end) datetime for a given period string."""
    now = datetime.now()
    if period == "7d":
        start = now - timedelta(days=7)
    elif period == "30d":
        start = now - timedelta(days=30)
    elif period == "90d":
        start = now - timedelta(days=90)
    else:
        start = datetime(2020, 1, 1)
    return start, now


def format_date(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def format_datetime(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M")


def is_past(dt: datetime) -> bool:
    return dt < datetime.now()


def get_dates_in_range(start: datetime, end: datetime) -> list[str]:
    """Return list of date strings between start and end."""
    dates = []
    current = start
    while current <= end:
        dates.append(format_date(current))
        current += timedelta(days=1)
    return dates
