from datetime import date, datetime, time
from unittest import mock
from zoneinfo import ZoneInfo

import pytest

from apps.audit.models import AuditEvent
from apps.reservations import alerts, tasks
from apps.reservations.models import Reservation, ReservationEvent
from apps.reservations.tests.factories import make_reservation

TZ = ZoneInfo("America/Sao_Paulo")
DAY = date(2026, 12, 14)  # Monday


def at(h, m, day=DAY):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)


@pytest.fixture
def tol30(restaurant):
    from apps.configuration.models import ReservationRulesVersion
    ReservationRulesVersion.objects.filter(restaurant=restaurant).update(
        late_tolerance_minutes=30)


def test_expire_after_tolerance_only_occupying(restaurant, tol30):
    c = make_reservation(restaurant, DAY, time(12, 0))
    pc = make_reservation(restaurant, DAY, time(12, 0), status="presence_confirmed")
    others = [make_reservation(restaurant, DAY, time(12, 0), status=s)
              for s in ("completed", "pending", "cancelled")]
    tasks.sweep(now=at(12, 29))
    c.refresh_from_db()
    assert c.status == "confirmed"
    tasks.sweep(now=at(12, 30))
    c.refresh_from_db(), pc.refresh_from_db()
    assert (c.status, pc.status) == ("expired", "expired")
    assert [Reservation.objects.get(pk=o.pk).status for o in others] == [
        "completed", "pending", "cancelled"]


def test_expire_null_tolerance_is_zero(restaurant):
    from apps.configuration.models import ReservationRulesVersion
    ReservationRulesVersion.objects.filter(restaurant=restaurant).update(
        late_tolerance_minutes=None)
    r = make_reservation(restaurant, DAY, time(12, 0))
    tasks.sweep(now=at(11, 59))
    r.refresh_from_db()
    assert r.status == "confirmed"
    tasks.sweep(now=at(12, 0))
    r.refresh_from_db()
    assert r.status == "expired"


def test_expire_records_event_without_actor(restaurant, tol30):
    r = make_reservation(restaurant, DAY, time(12, 0), status="presence_unconfirmed")
    tasks.sweep(now=at(13, 0))
    event = ReservationEvent.objects.get(reservation=r)
    assert (event.kind, event.actor, event.from_status, event.to_status) == (
        "expired", None, "presence_unconfirmed", "expired")
    audit = AuditEvent.objects.get(action="reservation.expired")
    assert audit.target_id == str(r.pk)


def test_open_minutes_skip_closed_time(restaurant):
    created = at(15, 20)
    assert alerts.open_minutes_between(restaurant, created, at(19, 29)) == 29
    assert alerts.open_minutes_between(restaurant, created, at(19, 30)) == 30


def test_open_minutes_across_days(restaurant):
    # Monday only has hours: 12-15 and 19-23. From Monday 22:00 to next Monday 12:30.
    start = at(22, 0)
    end = at(12, 30, date(2026, 12, 21))
    assert alerts.open_minutes_between(restaurant, start, end) == 60 + 30
    assert alerts.open_minutes_between(restaurant, end, start) == 0


def test_pending_alert_set_once(restaurant):
    r = make_reservation(restaurant, DAY, time(20, 0), status="pending")
    Reservation.objects.filter(pk=r.pk).update(created_at=at(19, 0))
    tasks.sweep(now=at(19, 29))
    r.refresh_from_db()
    assert r.pending_alerted_at is None
    tasks.sweep(now=at(19, 30))
    r.refresh_from_db()
    assert r.pending_alerted_at == at(19, 30)
    tasks.sweep(now=at(20, 0))
    r.refresh_from_db()
    assert r.pending_alerted_at == at(19, 30)


def test_counts_by_role(restaurant, people):
    make_reservation(restaurant, DAY, time(12, 0), status="pending")
    make_reservation(restaurant, DAY, time(12, 0), status="pending",
                     pending_alerted_at=at(13, 0))
    make_reservation(restaurant, DAY, time(12, 0), party_size=9, large_group_alert=True)
    make_reservation(restaurant, DAY, time(12, 0), party_size=9, large_group_alert=True,
                     large_group_seen_at=at(13, 0))
    want = {"pending": 2, "pending_overdue": 1, "large_group_unseen": 1}
    assert alerts.counts(restaurant, people["admin"]) == want
    assert alerts.counts(restaurant, people["manager"]) == want
    assert alerts.counts(restaurant, people["attendant"]) == {
        "pending": 0, "pending_overdue": 0, "large_group_unseen": 0}


def test_sweep_isolates_failing_item(restaurant, tol30):
    a = make_reservation(restaurant, DAY, time(12, 0))
    b = make_reservation(restaurant, DAY, time(12, 0))
    real = tasks.services.expire

    def flaky(pk, *args, **kwargs):
        if pk == a.pk:
            raise RuntimeError("boom")
        return real(pk, *args, **kwargs)

    with mock.patch.object(tasks.services, "expire", side_effect=flaky):
        result = tasks.sweep(now=at(14, 0))
    a.refresh_from_db(), b.refresh_from_db()
    assert (a.status, b.status) == ("confirmed", "expired")
    assert result["expired"] == 1


def test_open_minutes_capped_at_eight_days(restaurant):
    # Mon 14 22:00-23:00 (60) + Mon 21 12-15 and 19-23 (420); the 28th is beyond 8 days.
    assert alerts.open_minutes_between(restaurant, at(22, 0),
                                       at(12, 0, date(2026, 12, 28))) == 60 + 420


def test_open_minutes_closed_exception_day_counts_zero(restaurant):
    from apps.configuration.models import DateException, HoursVersion
    version = HoursVersion.objects.get(restaurant=restaurant, status="published")
    DateException.objects.create(version=version, date=DAY, closed=True)
    end = at(12, 30, date(2026, 12, 21))
    assert alerts.open_minutes_between(restaurant, at(12, 0), end) == 30


def test_alert_isolates_failing_item(restaurant):
    a = make_reservation(restaurant, DAY, time(20, 0), status="pending")
    b = make_reservation(restaurant, DAY, time(20, 0), status="pending")
    Reservation.objects.filter(pk__in=[a.pk, b.pk]).update(created_at=at(19, 0))
    real = tasks.open_minutes_between

    def flaky(restaurant_, created_at, now):
        flaky.calls += 1
        if flaky.calls == 1:
            raise RuntimeError("boom")
        return real(restaurant_, created_at, now)

    flaky.calls = 0
    with mock.patch.object(tasks, "open_minutes_between", side_effect=flaky):
        result = tasks.sweep(now=at(19, 45))
    assert result["alerted"] == 1
    assert Reservation.objects.filter(pending_alerted_at__isnull=False).count() == 1


def test_expire_skips_reservation_moved_after_read(restaurant, tol30):
    from apps.reservations import services
    r = make_reservation(restaurant, DAY, time(12, 0))
    old_date, old_time = r.date, r.time
    Reservation.objects.filter(pk=r.pk).update(time=time(19, 0))
    assert services.expire(r.pk, restaurant, from_status="confirmed", date=old_date,
                           time=old_time) is False
    r.refresh_from_db()
    assert r.status == "confirmed"
    assert services.expire(r.pk, restaurant, from_status="confirmed", date=DAY,
                           time=time(19, 0)) is True
