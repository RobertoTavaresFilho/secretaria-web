from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from apps.reservations.availability import allowed_times, check
from apps.reservations.tests.factories import make_reservation, publish_hours, publish_rules
from apps.tenants.models import Restaurant

DAY = date(2026, 12, 14)  # a Monday
TZ = ZoneInfo("America/Sao_Paulo")
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=TZ)


@pytest.fixture
def restaurant(db):
    restaurant = Restaurant.objects.create(name="Casa", slug="casa")
    publish_hours(restaurant)
    publish_rules(restaurant)
    return restaurant


def codes(restaurant, at, party=4, now=NOW, day=DAY, **extra):
    return [v.code for v in check(restaurant, day=day, at=at, party_size=party, now=now, **extra)]


def test_valid_slot_has_no_violations(restaurant):
    assert check(restaurant, day=DAY, at=time(12, 15), party_size=4, now=NOW) == []


def test_window_edges_inclusive(restaurant):
    assert codes(restaurant, time(12, 30)) == []
    assert codes(restaurant, time(19, 30)) == []
    found = check(restaurant, day=DAY, at=time(12, 45), party_size=4, now=NOW)
    assert [v.code for v in found] == ["outside_window"]
    assert found[0].message == ("O horário 12:45 está fora da janela de reservas "
                                "(12:00 às 12:30).")


def test_time_after_close_is_closed(restaurant):
    assert codes(restaurant, time(15, 0)) == ["closed"]
    assert codes(restaurant, time(16, 0)) == ["closed"]


def test_off_grid(restaurant):
    found = check(restaurant, day=DAY, at=time(12, 10), party_size=4, now=NOW)
    assert [v.code for v in found] == ["off_grid"]
    assert found[0].message == ("Os horários de reserva são de 15 em 15 minutos a partir "
                                "de 12:00.")


def test_too_soon_and_in_past(restaurant):
    assert codes(restaurant, time(12, 15), now=datetime(2026, 12, 14, 11, 30, tzinfo=TZ)) == [
        "too_soon"]
    assert codes(restaurant, time(12, 15), now=datetime(2026, 12, 14, 12, 20, tzinfo=TZ)) == [
        "in_past"]


def test_now_is_compared_in_restaurant_timezone(restaurant):
    utc_now = datetime(2026, 12, 14, 14, 20, tzinfo=ZoneInfo("UTC"))  # 11:20 in Sao Paulo
    assert codes(restaurant, time(12, 15), now=utc_now) == ["too_soon"]


def test_group_sizes(restaurant):
    assert codes(restaurant, time(12, 15), party=8) == []
    assert codes(restaurant, time(12, 15), party=10) == []
    found = check(restaurant, day=DAY, at=time(12, 15), party_size=11, now=NOW)
    assert [v.code for v in found] == ["large_group"]
    assert found[0].message == "Grupos acima de 10 pessoas precisam de aprovação."


def test_slot_full_counts_reservations_not_people(restaurant):
    for _ in range(3):
        make_reservation(restaurant, DAY, time(12, 0), 2)
    found = check(restaurant, day=DAY, at=time(12, 0), party_size=2, now=NOW)
    assert [v.code for v in found] == ["slot_full"]
    assert found[0].message == "O horário 12:00 já tem o máximo de 3 reservas."
    assert codes(restaurant, time(12, 15), party=2) == []


def test_over_capacity_sums_shift(restaurant):
    make_reservation(restaurant, DAY, time(12, 0), 20)
    make_reservation(restaurant, DAY, time(12, 15), 18)
    found = check(restaurant, day=DAY, at=time(12, 30), party_size=4, now=NOW)
    assert [v.code for v in found] == ["over_capacity"]
    assert found[0].message == ("Não há mais vagas neste turno: passaria da capacidade em "
                                "2 pessoas.")
    assert codes(restaurant, time(19, 0), party=4) == []


def test_non_occupying_states_ignored(restaurant):
    for status in ("pending", "cancelled", "declined", "expired"):
        for _ in range(3):
            make_reservation(restaurant, DAY, time(12, 0), 20, status=status)
    assert codes(restaurant, time(12, 0)) == []


@pytest.mark.parametrize("status", ["confirmed", "presence_confirmed", "presence_unconfirmed",
                                    "completed"])
def test_occupying_states_count(restaurant, status):
    for _ in range(3):
        make_reservation(restaurant, DAY, time(12, 0), 2, status=status)
    assert codes(restaurant, time(12, 0)) == ["slot_full"]


def test_exclude_id_ignores_self(restaurant):
    own = make_reservation(restaurant, DAY, time(12, 0), 20)
    make_reservation(restaurant, DAY, time(12, 0), 2)
    make_reservation(restaurant, DAY, time(12, 0), 2)
    assert codes(restaurant, time(12, 0)) == ["slot_full"]
    assert codes(restaurant, time(12, 0), exclude_id=own.pk) == []


def test_other_restaurant_reservations_ignored(restaurant):
    other = Restaurant.objects.create(name="Outra", slug="outra")
    for _ in range(3):
        make_reservation(other, DAY, time(12, 0), 20)
    assert codes(restaurant, time(12, 0)) == []


def test_null_rules_do_not_limit(db):
    restaurant = Restaurant.objects.create(name="Livre", slug="livre")
    publish_hours(restaurant)
    publish_rules(restaurant, total_capacity=None, max_reservations_per_slot=None,
                  slot_interval_minutes=None, booking_window_minutes=None)
    for _ in range(5):
        make_reservation(restaurant, DAY, time(12, 0), 30)
    assert codes(restaurant, time(12, 0)) == []
    assert codes(restaurant, time(14, 45)) == []
    assert [t["time"] for t in allowed_times(restaurant, DAY)][:3] == ["12:00", "12:15", "12:30"]


def test_exception_date_overrides_week(restaurant):
    from apps.configuration.models import HoursVersion

    HoursVersion.objects.filter(restaurant=restaurant).delete()
    publish_hours(restaurant, exceptions=[(DAY, True, [])])
    assert codes(restaurant, time(12, 15)) == ["closed"]


def test_no_rules(db):
    restaurant = Restaurant.objects.create(name="Sem", slug="sem")
    publish_hours(restaurant)
    found = check(restaurant, day=DAY, at=time(12, 15), party_size=4, now=NOW)
    assert [v.code for v in found] == ["no_rules"]
    assert found[0].message == ("As reservas ainda não estão configuradas: publique os "
                                "horários e as regras de reserva.")


def test_allowed_times_lists_grid_with_occupancy(restaurant):
    make_reservation(restaurant, DAY, time(12, 0), 6)
    make_reservation(restaurant, DAY, time(12, 0), 4)
    listed = allowed_times(restaurant, DAY)
    assert [t["time"] for t in listed] == ["12:00", "12:15", "12:30", "19:00", "19:15", "19:30"]
    assert listed[0] == {"time": "12:00", "reservations": 2, "limit": 3, "shift_people": 10,
                         "capacity": 40}
    assert listed[1]["reservations"] == 0 and listed[1]["shift_people"] == 10
    assert listed[3]["shift_people"] == 0
