"""Pending-reservation alert clock and the panel's alert counters."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apps.configuration.services.read import effective_hours
from apps.identity.models import User
from apps.reservations.models import Reservation

PENDING_ALERT_MINUTES = 30
MAX_DAYS = 8


def open_minutes_between(restaurant, start: datetime, end: datetime) -> int:
    """Minutes the restaurant is open between start and end (local time, across days).

    Looks at no more than 8 days; past that it returns what was accumulated.
    """
    tz = ZoneInfo(restaurant.timezone)
    start, end = start.astimezone(tz), end.astimezone(tz)
    if end <= start:
        return 0
    total = 0.0
    day = start.date()
    for _ in range(MAX_DAYS):
        if day > end.date():
            break
        hours = effective_hours(restaurant, day)
        for opens_at, closes_at in (hours.periods if hours else ()):
            opens = datetime.combine(day, opens_at, tzinfo=tz)
            closes = datetime.combine(day, closes_at, tzinfo=tz)
            if closes <= opens:
                closes += timedelta(days=1)
            overlap = min(closes, end) - max(opens, start)
            if overlap.total_seconds() > 0:
                total += overlap.total_seconds() / 60
        day += timedelta(days=1)
    return int(total)


def counts(restaurant, user) -> dict:
    zero = {"pending": 0, "pending_overdue": 0, "large_group_unseen": 0}
    if user.role not in (User.Role.ADMIN, User.Role.MANAGER):
        return zero
    rows = Reservation.objects.filter(restaurant=restaurant)
    pending = rows.filter(status=Reservation.Status.PENDING)
    return {
        "pending": pending.count(),
        "pending_overdue": pending.filter(pending_alerted_at__isnull=False).count(),
        "large_group_unseen": rows.filter(
            large_group_alert=True, large_group_seen_at__isnull=True,
            status__in=Reservation.OCCUPYING).count(),
    }
