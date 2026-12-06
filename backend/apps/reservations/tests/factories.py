from datetime import time

from apps.configuration.models import (
    DateException,
    ExceptionPeriod,
    HoursVersion,
    ReservationRulesVersion,
    WeeklyPeriod,
)
from apps.reservations.models import Reservation

DEFAULT_RULES = {"total_capacity": 40, "max_reservations_per_slot": 3,
                 "slot_interval_minutes": 15, "booking_window_minutes": 30,
                 "late_tolerance_minutes": 15}
LUNCH_AND_DINNER = [(time(12, 0), time(15, 0)), (time(19, 0), time(23, 0))]


def publish_hours(restaurant, periods=LUNCH_AND_DINNER, weekday=0, exceptions=()):
    """Publish hours directly. `exceptions` is a list of (date, closed, periods)."""
    version = HoursVersion.objects.create(restaurant=restaurant, status="published", number=1)
    for opens_at, closes_at in periods:
        WeeklyPeriod.objects.create(version=version, weekday=weekday, opens_at=opens_at,
                                    closes_at=closes_at)
    for day, closed, day_periods in exceptions:
        exception = DateException.objects.create(version=version, date=day, closed=closed)
        for opens_at, closes_at in day_periods:
            ExceptionPeriod.objects.create(exception=exception, opens_at=opens_at,
                                           closes_at=closes_at)
    return version


def publish_rules(restaurant, **overrides):
    """Publish rules directly (the API refuses empty rules, the read contract allows them)."""
    values = {**DEFAULT_RULES, **overrides}
    return ReservationRulesVersion.objects.create(restaurant=restaurant, status="published",
                                                  number=1, **values)


def make_reservation(restaurant, day, at, party_size=2, status="confirmed", **extra):
    return Reservation.objects.create(
        restaurant=restaurant, customer_name=extra.pop("customer_name", "Cliente"),
        contact_phone=extra.pop("contact_phone", "11999990000"), date=day, time=at,
        party_size=party_size, status=status, **extra)
