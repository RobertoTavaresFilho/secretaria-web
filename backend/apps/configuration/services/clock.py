from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.utils import timezone


def local_now(restaurant, now: datetime | None = None) -> datetime:
    """The current moment on the restaurant's wall clock."""
    return (now or timezone.now()).astimezone(ZoneInfo(restaurant.timezone))


def local_today(restaurant, now: datetime | None = None) -> date:
    return local_now(restaurant, now).date()
