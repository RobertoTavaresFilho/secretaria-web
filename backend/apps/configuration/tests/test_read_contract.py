from datetime import date, datetime, timedelta, timezone

import pytest

from apps.configuration.services import clock
from apps.configuration.services.read import (
    national_holidays,
    published_reservation_rules,
    reservations_enabled,
)

RULES = {
    "total_capacity": 80,
    "max_reservations_per_slot": 6,
    "slot_interval_minutes": 30,
    "booking_window_minutes": 120,
    "late_tolerance_minutes": 15,
}
WEEKLY = [{"weekday": 0, "opens_at": "12:00", "closes_at": "15:00"}]


def publish(client, area, content):
    client.post(f"/api/config/{area}/draft/")
    assert client.put(f"/api/config/{area}/draft/", content, format="json").status_code == 200
    assert client.post(f"/api/config/{area}/publish/").status_code == 200


@pytest.mark.parametrize("year,carnival_monday,corpus_christi", [
    (2026, date(2026, 2, 16), date(2026, 6, 4)),
    (2027, date(2027, 2, 8), date(2027, 5, 27)),
])
def test_national_holidays_include_carnival_and_corpus_christi_as_optional(
        year, carnival_monday, corpus_christi):
    found = national_holidays(year)

    assert found[date(year, 4, 21)].kind == "feriado"
    assert found[date(year, 12, 25)].kind == "feriado"
    for offset in range(3):  # Carnaval (segunda e terça) e Quarta-feira de Cinzas
        assert found[carnival_monday + timedelta(days=offset)].kind == "ponto facultativo"
    assert found[carnival_monday].name == "Carnaval"
    assert found[carnival_monday + timedelta(days=2)].name == "Quarta-feira de Cinzas"
    assert found[corpus_christi] == ("Corpus Christi", "ponto facultativo")
    # Other optional entries of the package stay out.
    for excluded in (date(year, 10, 28), date(year, 12, 24), date(year, 12, 31)):
        assert excluded not in found


@pytest.mark.django_db
@pytest.mark.parametrize("hours,rules,expected", [
    (False, False, False), (True, False, False), (False, True, False), (True, True, True)])
def test_reservations_enabled_requires_both_areas(people, client_for, hours, rules, expected):
    client = client_for(people["admin"])
    restaurant = people["admin"].restaurant
    if hours:
        publish(client, "hours", {"weekly": WEEKLY, "exceptions": []})
    if rules:
        publish(client, "reservation-rules", RULES)

    assert reservations_enabled(restaurant) is expected
    assert published_reservation_rules(restaurant) == (RULES if rules else None)


@pytest.mark.django_db
def test_rules_warning_when_window_exceeds_shortest_period(people, client_for):
    client = client_for(people["admin"])
    publish(client, "hours", {"weekly": [{"weekday": 0, "opens_at": "12:00",
                                          "closes_at": "15:00"}], "exceptions": [
        {"date": "2026-12-24", "closed": False, "periods": [
            {"opens_at": "18:00", "closes_at": "19:30"}]}]})
    client.post("/api/config/reservation-rules/draft/")

    ok = client.put("/api/config/reservation-rules/draft/",
                    {**RULES, "booking_window_minutes": 90}, format="json")
    assert ok.json()["warnings"] == []

    big = client.put("/api/config/reservation-rules/draft/",
                     {**RULES, "booking_window_minutes": 100}, format="json")
    assert big.json()["warnings"] == [
        "A janela após a abertura (100 min) é maior que o período de funcionamento "
        "mais curto (90 min)."]


@pytest.mark.django_db
def test_clock_uses_restaurant_timezone(tenants):
    restaurant = tenants[0]
    now = datetime(2026, 12, 25, 1, 30, tzinfo=timezone.utc)

    assert clock.local_now(restaurant, now).hour == 22
    assert clock.local_today(restaurant, now) == date(2026, 12, 24)
