import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from celery import shared_task
from django.db.models import Q
from django.utils import timezone

from apps.configuration.services.read import published_reservation_rules
from apps.reservations import services
from apps.reservations.alerts import PENDING_ALERT_MINUTES, open_minutes_between
from apps.reservations.models import Reservation
from apps.tenants.models import Restaurant

logger = logging.getLogger(__name__)

EXPIRABLE = (Reservation.Status.CONFIRMED, Reservation.Status.PRESENCE_CONFIRMED,
             Reservation.Status.PRESENCE_UNCONFIRMED)


def _expire(restaurant, now) -> int:
    rules = published_reservation_rules(restaurant) or {}
    tolerance = timedelta(minutes=rules.get("late_tolerance_minutes") or 0)
    tz = ZoneInfo(restaurant.timezone)
    local_now = now.astimezone(tz)
    expired = 0
    candidates = Reservation.objects.filter(
        restaurant=restaurant, status__in=EXPIRABLE, date__lte=local_now.date(),
    ).values_list("pk", "status", "date", "time")
    for pk, status, day, at in candidates:
        if datetime.combine(day, at, tzinfo=tz) + tolerance > local_now:
            continue
        try:
            expired += services.expire(pk, restaurant, from_status=status, date=day,
                                       time=at)
        except Exception:
            logger.exception("Reservation expiry failed for reservation id=%s", pk)
    return expired


def _alert(restaurant, now) -> int:
    alerted = 0
    pending = Reservation.objects.filter(
        restaurant=restaurant, status=Reservation.Status.PENDING,
        pending_alerted_at__isnull=True).values_list("pk", "created_at")
    for pk, created_at in pending:
        try:
            if open_minutes_between(restaurant, created_at, now) < PENDING_ALERT_MINUTES:
                continue
            alerted += Reservation.objects.filter(
                pk=pk, status=Reservation.Status.PENDING, pending_alerted_at__isnull=True,
            ).update(pending_alerted_at=now)
        except Exception:
            logger.exception("Pending alert failed for reservation id=%s", pk)
    return alerted


def sweep(now=None) -> dict:
    now = now or timezone.now()
    ids = Reservation.objects.filter(
        Q(status__in=EXPIRABLE)
        | Q(status=Reservation.Status.PENDING, pending_alerted_at__isnull=True),
    ).values_list("restaurant_id", flat=True).distinct()
    expired = alerted = 0
    for restaurant in Restaurant.objects.filter(pk__in=list(ids)).order_by("pk"):
        try:
            expired += _expire(restaurant, now)
            alerted += _alert(restaurant, now)
        except Exception:
            logger.exception("Reservation sweep failed for restaurant id=%s", restaurant.pk)
    return {"expired": expired, "alerted": alerted}


@shared_task(name="reservations.sweep")
def sweep_reservations() -> dict:
    """Expire no-shows past the tolerance and flag late pending requests: every 60 s."""
    return sweep()
