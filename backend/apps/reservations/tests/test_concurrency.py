"""Real races on the PostgreSQL day lock. SQLite has no row locks, so these skip there."""
import threading
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from django.db import connection, connections
from django.db.models import Sum

from apps.reservations import services as svc
from apps.reservations.models import Reservation
from apps.reservations.tests.factories import make_reservation, publish_hours, publish_rules

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(connection.vendor != "postgresql", reason="requires PostgreSQL row locks"),
]

D1 = date(2026, 12, 14)
D2 = date(2026, 12, 21)  # also a Monday
NOW = datetime(2026, 12, 10, 10, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))


def run_racing(*targets):
    barrier = threading.Barrier(len(targets))
    results = [None] * len(targets)

    def runner(index, target):
        try:
            barrier.wait()
            results[index] = ("ok", target())
        except Exception as exc:  # noqa: BLE001 - the test inspects the outcome
            results[index] = ("error", exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=runner, args=(i, t)) for i, t in enumerate(targets)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not any(thread.is_alive() for thread in threads), "deadlock or hang"
    return results


@pytest.fixture
def setup(db):
    from apps.identity.models import User
    from apps.tenants.models import Restaurant
    restaurant = Restaurant.objects.create(name="Casa", slug="casa")
    publish_hours(restaurant)
    publish_rules(restaurant, total_capacity=10, max_reservations_per_slot=10)
    admin = User.objects.create_user(email="a@example.com", password="Initial-password-123",
                                     restaurant=restaurant, role="admin", is_active=True)
    return restaurant, admin


def inp(day=D1, size=4, at=time(12, 15), phone="11987654321"):
    return svc.ReservationInput("Cliente", phone, day, at, size)


def seated(restaurant, day):
    return Reservation.objects.filter(
        restaurant=restaurant, date=day, status__in=Reservation.OCCUPYING
    ).aggregate(t=Sum("party_size"))["t"] or 0


def test_two_creates_last_seat_only_one_wins(setup):
    restaurant, admin = setup
    make_reservation(restaurant, D1, time(12, 0), party_size=6)
    results = run_racing(
        lambda: svc.create(restaurant, inp(), actor=admin, now=NOW),
        lambda: svc.create(restaurant, inp(phone="11987654322"), actor=admin, now=NOW))
    wins = [v for kind, v in results if kind == "ok"]
    losses = [v for kind, v in results if kind == "error"]
    assert len(wins) == 1 and len(losses) == 1
    assert isinstance(losses[0], svc.ReservationRejected)
    assert losses[0].violations[0].code == "over_capacity"
    assert seated(restaurant, D1) == 10


def test_approve_vs_create_last_seat(setup):
    restaurant, admin = setup
    make_reservation(restaurant, D1, time(12, 0), party_size=6)
    pending = make_reservation(restaurant, D1, time(12, 30), party_size=4, status="pending")
    results = run_racing(
        lambda: svc.approve(pending.pk, restaurant, actor=admin, now=NOW),
        lambda: svc.create(restaurant, inp(), actor=admin, now=NOW))
    assert sorted(kind for kind, _ in results) == ["error", "ok"]
    loser = next(v for kind, v in results if kind == "error")
    assert isinstance(loser, svc.ReservationRejected)
    assert seated(restaurant, D1) == 10


def test_move_between_days_concurrent_no_deadlock(setup):
    restaurant, admin = setup
    mover = svc.create(restaurant, inp(day=D1, size=2), actor=admin, now=NOW)
    results = run_racing(
        lambda: svc.update(mover.pk, restaurant, inp(day=D2, size=2), actor=admin, now=NOW),
        lambda: svc.create(restaurant, inp(day=D1, size=3, phone="11987654322"),
                           actor=admin, now=NOW),
        lambda: svc.create(restaurant, inp(day=D2, size=3, phone="11987654323"),
                           actor=admin, now=NOW),
        lambda: svc.create(restaurant, inp(day=D1, size=3, phone="11987654324"),
                           actor=admin, now=NOW))
    assert all(kind == "ok" for kind, _ in results), results
    assert seated(restaurant, D1) == 6
    assert seated(restaurant, D2) == 5


def test_move_vs_create_destination_last_seat(setup):
    restaurant, admin = setup
    make_reservation(restaurant, D2, time(12, 0), party_size=6)
    mover = svc.create(restaurant, inp(day=D1, size=4), actor=admin, now=NOW)
    results = run_racing(
        lambda: svc.update(mover.pk, restaurant, inp(day=D2, size=4), actor=admin, now=NOW),
        lambda: svc.create(restaurant, inp(day=D2, size=4, phone="11987654322"),
                           actor=admin, now=NOW))
    assert sorted(kind for kind, _ in results) == ["error", "ok"]
    loser = next(v for kind, v in results if kind == "error")
    assert isinstance(loser, svc.ReservationRejected)
    assert seated(restaurant, D2) == 10


def test_opposite_moves_no_deadlock(setup):
    restaurant, admin = setup
    one = svc.create(restaurant, inp(day=D1, size=2), actor=admin, now=NOW)
    two = svc.create(restaurant, inp(day=D2, size=2, phone="11987654322"), actor=admin,
                     now=NOW)
    results = run_racing(
        lambda: svc.update(one.pk, restaurant, inp(day=D2, size=2), actor=admin, now=NOW),
        lambda: svc.update(two.pk, restaurant, inp(day=D1, size=2, phone="11987654322"),
                           actor=admin, now=NOW))
    assert all(kind == "ok" for kind, _ in results), results
    assert seated(restaurant, D1) == 2 and seated(restaurant, D2) == 2
