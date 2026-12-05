from datetime import date, time

import pytest

from apps.configuration.services.read import effective_hours

URL = "/api/config/hours/"
DRAFT = f"{URL}draft/"
MONDAY_LUNCH = {"weekday": 0, "opens_at": "12:00", "closes_at": "15:00"}
FRIDAY_LUNCH = {"weekday": 4, "opens_at": "12:00", "closes_at": "15:00"}
CHRISTMAS = date(2026, 12, 25)  # a Friday


@pytest.fixture
def admin(people, client_for):
    client = client_for(people["admin"])
    client.post(DRAFT)
    return client


def put(client, weekly=(), exceptions=()):
    return client.put(DRAFT, {"weekly": list(weekly), "exceptions": list(exceptions)},
                      format="json")


def publish(client, weekly=(), exceptions=()):
    assert put(client, weekly, exceptions).status_code == 200
    assert client.post(f"{URL}publish/").status_code == 200


def test_overlapping_periods_rejected_and_draft_unchanged(admin):
    assert put(admin, [MONDAY_LUNCH]).status_code == 200

    bad = put(admin, [MONDAY_LUNCH, {"weekday": 0, "opens_at": "14:00", "closes_at": "16:00"}])

    assert bad.status_code == 400
    assert bad.json() == {"weekly": ["Segunda: os períodos não podem se sobrepor."]}
    assert admin.get(DRAFT).json()["content"] == {
        "weekly": [MONDAY_LUNCH], "exceptions": []}


def test_touching_periods_allowed(admin):
    second = {"weekday": 0, "opens_at": "15:00", "closes_at": "18:00"}

    assert put(admin, [MONDAY_LUNCH, second]).status_code == 200


def test_crossing_midnight_rejected(admin):
    bad = put(admin, [{"weekday": 6, "opens_at": "22:00", "closes_at": "01:00"}])

    assert bad.status_code == 400
    assert bad.json() == {"weekly": [
        "Domingo: o fechamento deve ser depois da abertura. Períodos que passam da meia-noite "
        "não são aceitos; use 23:59 como fechamento."]}


def test_invalid_weekday_rejected(admin):
    assert put(admin, [{**MONDAY_LUNCH, "weekday": 7}]).status_code == 400


def test_closed_exception_with_periods_rejected(admin):
    bad = put(admin, exceptions=[{"date": "2026-12-25", "closed": True, "note": "Natal",
                                  "periods": [{"opens_at": "12:00", "closes_at": "15:00"}]}])

    assert bad.status_code == 400


def test_open_exception_without_periods_rejected(admin):
    bad = put(admin, exceptions=[{"date": "2026-12-25", "closed": False, "periods": []}])

    assert bad.status_code == 400


def test_overlapping_exception_periods_rejected(admin):
    bad = put(admin, exceptions=[{"date": "2026-12-25", "closed": False, "periods": [
        {"opens_at": "12:00", "closes_at": "15:00"},
        {"opens_at": "14:00", "closes_at": "16:00"}]}])

    assert bad.status_code == 400
    # DRF keys list-serializer errors by item index.
    assert bad.json() == {"exceptions": {
        "0": {"periods": ["25/12/2026: os períodos não podem se sobrepor."]}}}


def test_duplicate_exception_dates_rejected(admin):
    closed = {"date": "2026-12-25", "closed": True, "periods": []}

    assert put(admin, exceptions=[closed, closed]).status_code == 400


def test_content_roundtrip_sorted(admin):
    evening = {"weekday": 0, "opens_at": "19:00", "closes_at": "23:00"}
    exception = {"date": "2026-12-25", "closed": False, "note": "Ceia",
                 "periods": [{"opens_at": "19:00", "closes_at": "22:00"}]}
    closed = {"date": "2026-12-24", "closed": True, "note": "", "periods": []}

    put(admin, [evening, MONDAY_LUNCH], [exception, closed])

    assert admin.get(DRAFT).json()["content"] == {
        "weekly": [MONDAY_LUNCH, evening], "exceptions": [closed, exception]}


def test_all_closed_week_can_be_published(admin):
    publish(admin)

    assert admin.get(URL).json()["published"] == {"weekly": [], "exceptions": []}


def test_new_draft_copies_published_hours(admin):
    exception = {"date": "2026-12-25", "closed": True, "note": "Natal", "periods": []}
    publish(admin, [MONDAY_LUNCH], [exception])

    admin.post(DRAFT)

    assert admin.get(DRAFT).json()["content"] == {
        "weekly": [MONDAY_LUNCH], "exceptions": [exception]}


def test_changes_counts_weekdays_and_exceptions(admin):
    publish(admin, [MONDAY_LUNCH])

    admin.post(DRAFT)
    response = put(admin, [MONDAY_LUNCH, FRIDAY_LUNCH],
                   [{"date": "2026-12-25", "closed": True, "periods": []}])

    assert response.json()["changes"] == {"added": 2, "changed": 0, "removed": 0}


@pytest.mark.django_db
def test_exception_overrides_weekly_and_holiday(admin, people):
    restaurant = people["admin"].restaurant
    publish(admin, [FRIDAY_LUNCH])

    day = effective_hours(restaurant, CHRISTMAS)
    assert day.periods == ((time(12), time(15)),)
    assert day.source == "weekly"
    assert day.holiday == "Natal"
    assert day.holiday_kind == "feriado"

    admin.post(DRAFT)
    put(admin, [FRIDAY_LUNCH], [{"date": "2026-12-25", "closed": True, "periods": []}])
    admin.post(f"{URL}publish/")

    day = effective_hours(restaurant, CHRISTMAS)
    assert day.periods == ()
    assert day.source == "exception"


@pytest.mark.django_db
def test_optional_holiday_marks_the_day_without_changing_hours(admin, people):
    publish(admin, [{"weekday": 1, "opens_at": "12:00", "closes_at": "15:00"}])

    day = effective_hours(people["admin"].restaurant, date(2026, 2, 17))  # Carnaval, a Tuesday

    assert day.holiday == "Carnaval"
    assert day.holiday_kind == "ponto facultativo"
    assert day.periods == ((time(12), time(15)),)
    assert day.source == "weekly"


@pytest.mark.django_db
def test_two_periods_same_day(admin, people):
    publish(admin, [{"weekday": 4, "opens_at": "19:00", "closes_at": "23:00"}, FRIDAY_LUNCH])

    day = effective_hours(people["admin"].restaurant, date(2026, 12, 18))

    assert day.periods == ((time(12), time(15)), (time(19), time(23)))
    assert day.holiday is None
    assert day.timezone == "America/Sao_Paulo"


@pytest.mark.django_db
def test_effective_hours_carries_restaurant_timezone(admin, people):
    restaurant = people["admin"].restaurant
    restaurant.timezone = "America/Manaus"
    restaurant.save()
    publish(admin, [FRIDAY_LUNCH])

    assert effective_hours(restaurant, date(2026, 12, 18)).timezone == "America/Manaus"


@pytest.mark.django_db
def test_effective_hours_none_without_published_version(admin, people):
    put(admin, [MONDAY_LUNCH])

    assert effective_hours(people["admin"].restaurant, date(2026, 12, 14)) is None


@pytest.mark.django_db
def test_holidays_endpoint(admin):
    response = admin.get(f"{URL}holidays/?year=2026")

    assert response.status_code == 200
    by_date = {item["date"]: item for item in response.json()}
    assert by_date["2026-04-21"] == {"date": "2026-04-21", "name": "Tiradentes",
                                     "kind": "feriado"}
    assert by_date["2026-02-17"] == {"date": "2026-02-17", "name": "Carnaval",
                                     "kind": "ponto facultativo"}
    assert "2026-12-24" not in by_date
    assert admin.get(f"{URL}holidays/?year=abc").status_code == 200


def test_holidays_endpoint_denied_to_attendant(people, client_for):
    assert client_for(people["attendant"]).get(f"{URL}holidays/").status_code == 403
