from datetime import date, time

import pytest
from rest_framework.test import APIClient

from apps.configuration.models import DateException
from apps.identity.models import User
from apps.reservations import services as svc
from apps.reservations.models import Reservation
from apps.reservations.tests.factories import make_reservation
from apps.tenants.models import Restaurant

BASE = "/api/reservations/"
DAY = date(2030, 1, 7)  # a Monday, far enough ahead to never be "past"
assert DAY.weekday() == 0


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def api(people):
    return {role: client_for(user) for role, user in people.items()}


def body(**over):
    return {"customer_name": "Maria Silva", "contact_phone": "(11) 98765-4321",
            "date": DAY.isoformat(), "time": "12:15", "party_size": 4, "notes": "Janela",
            **over}


def test_day_view_groups_shifts_and_counts(restaurant, api):
    make_reservation(restaurant, DAY, time(12, 0), 4)
    make_reservation(restaurant, DAY, time(19, 30), 6, status="presence_confirmed")
    make_reservation(restaurant, DAY, time(20, 0), 5, status="pending")
    make_reservation(restaurant, DAY, time(20, 0), 9, status="cancelled")
    response = api["admin"].get(BASE, {"date": DAY.isoformat()})
    assert response.status_code == 200
    data = response.json()
    assert data["date"] == DAY.isoformat() and data["timezone"] == "America/Sao_Paulo"
    assert data["shifts"] == [
        {"opens_at": "12:00", "closes_at": "15:00", "window_end": "12:30", "people": 4,
         "capacity": 40, "over_capacity": False},
        {"opens_at": "19:00", "closes_at": "23:00", "window_end": "19:30", "people": 6,
         "capacity": 40, "over_capacity": False}]
    assert [r["time"] for r in data["reservations"]] == ["12:00", "19:30", "20:00", "20:00"]
    first = data["reservations"][0]
    assert first["status_label"] == "Confirmada" and first["out_of_rules"] is False
    assert data["counts"] == {"pending": 1, "pending_overdue": 0, "large_group_unseen": 0}


def test_day_view_over_capacity_and_attendant_counts(restaurant, api):
    make_reservation(restaurant, DAY, time(12, 0), 41)
    data = api["attendant"].get(BASE, {"date": DAY.isoformat()}).json()
    assert data["shifts"][0]["over_capacity"] is True
    assert data["counts"] == {"pending": 0, "pending_overdue": 0, "large_group_unseen": 0}


def test_pending_list_paginated_all_dates(restaurant, api):
    for i in range(31):
        make_reservation(restaurant, date(2030, 2, 1 + i % 20), time(12, 0), 2,
                         status="pending")
    make_reservation(restaurant, DAY, time(12, 0), 2)  # confirmed: excluded
    first = api["manager"].get(BASE, {"status": "pending"}).json()
    assert len(first["results"]) == 30 and first["next_page"] == 2
    dates = [r["date"] for r in first["results"]]
    assert dates == sorted(dates)
    second = api["manager"].get(BASE, {"status": "pending", "page": 2}).json()
    assert len(second["results"]) == 1 and second["next_page"] is None
    assert "out_of_rules" not in first["results"][0]
    assert first["counts"]["pending"] == 31
    assert api["manager"].get(BASE, {"status": "pending", "page": "9999"}).status_code == 200
    assert api["manager"].get(BASE, {"status": "nope"}).status_code == 400


def test_invalid_date_and_month_400(api):
    assert api["admin"].get(BASE, {"date": "2030-13-01"}).status_code == 400
    assert api["admin"].get(BASE, {"date": ""}).status_code == 400
    assert api["admin"].get(BASE + "times/", {"date": "x"}).status_code == 400
    assert api["admin"].get(BASE + "month/", {"month": "2030-13"}).status_code == 400
    assert api["admin"].get(BASE + "month/").status_code == 400


def test_month_summary(restaurant, api):
    make_reservation(restaurant, DAY, time(12, 0), 4)
    make_reservation(restaurant, DAY, time(12, 0), 3, status="pending")
    make_reservation(restaurant, DAY, time(12, 0), 7, status="cancelled")
    days = api["admin"].get(BASE + "month/", {"month": "2030-01"}).json()["days"]
    assert len(days) == 31
    seventh = next(d for d in days if d["date"] == "2030-01-07")
    assert seventh == {"date": "2030-01-07", "people": 4, "pending": 1, "closed": False}
    tuesday = next(d for d in days if d["date"] == "2030-01-08")
    assert tuesday == {"date": "2030-01-08", "people": 0, "pending": 0, "closed": True}


def test_times_endpoint(restaurant, api):
    make_reservation(restaurant, DAY, time(12, 0), 2)
    times = api["attendant"].get(BASE + "times/", {"date": DAY.isoformat()}).json()["times"]
    assert [t["time"] for t in times] == ["12:00", "12:15", "12:30", "19:00", "19:15", "19:30"]
    assert times[0]["reservations"] == 1 and times[0]["limit"] == 3


def test_create_201_with_warning_on_duplicate(restaurant, api):
    first = api["attendant"].post(BASE, body(), format="json")
    assert first.status_code == 201
    assert first.json()["warning"] is None
    assert first.json()["contact_phone"] == "11987654321" and first.json()["notes"] == "Janela"
    assert first.json()["events"][0]["kind"] == "created"
    second = api["attendant"].post(BASE, body(time="19:00"), format="json")
    assert second.status_code == 201
    assert second.json()["warning"] == "Este telefone já tem uma reserva neste dia às 12:15."
    assert Reservation.objects.count() == 2


def test_create_validation_400(api):
    assert api["admin"].post(BASE, body(customer_name=" "), format="json").status_code == 400
    assert api["admin"].post(BASE, body(date="bad"), format="json").status_code == 400
    assert api["admin"].post(BASE, body(time="bad"), format="json").status_code == 400
    assert api["admin"].post(BASE, body(party_size=None), format="json").status_code == 400


def test_create_409_violations_forceable_flag_per_role(restaurant, api):
    payload = body(time="12:10", party_size=11)
    manager = api["manager"].post(BASE, payload, format="json")
    assert manager.status_code == 409
    data = manager.json()
    assert {v["code"] for v in data["violations"]} == {"off_grid", "large_group"}
    assert data["detail"] == data["violations"][0]["message"] and data["forceable"] is True
    assert api["attendant"].post(BASE, payload, format="json").json()["forceable"] is False
    closed = api["manager"].post(BASE, body(date="2030-01-08"), format="json")
    assert closed.status_code == 409 and closed.json()["forceable"] is False
    forced = api["manager"].post(BASE, {**payload, "force": True}, format="json")
    assert forced.status_code == 201 and forced.json()["forced"] is True


def test_attendant_force_403(api):
    response = api["attendant"].post(BASE, body(force=True), format="json")
    assert response.status_code == 403
    assert response.json()["detail"] == svc.FORCE_DENIED


def test_patch_and_actions_status_codes(restaurant, api, people):
    r = make_reservation(restaurant, DAY, time(12, 0), 2)
    url = f"{BASE}{r.pk}/"
    patched = api["attendant"].patch(url, body(time="12:30", party_size=3), format="json")
    assert patched.status_code == 200 and patched.json()["time"] == "12:30"
    assert patched.json()["events"][-1]["changes"]["time"] == ["12:00", "12:30"]
    assert api["attendant"].patch(url, body(time="12:10"), format="json").status_code == 409
    pending = make_reservation(restaurant, DAY, time(12, 0), 2, status="pending")
    purl = f"{BASE}{pending.pk}/"
    assert api["attendant"].post(purl + "approve/").status_code == 403
    assert api["attendant"].post(purl + "decline/").status_code == 403
    assert api["manager"].post(purl + "approve/", {"force": True}, format="json"
                               ).status_code == 200
    assert api["manager"].post(purl + "approve/").status_code == 409
    assert api["manager"].post(purl + "decline/").status_code == 409
    assert api["attendant"].post(purl + "cancel/").json()["status"] == "cancelled"
    assert api["attendant"].post(purl + "cancel/").status_code == 200
    assert api["attendant"].post(url + "complete/").status_code == 400  # future day
    assert api["manager"].post(url + "seen/").status_code == 409
    other = make_reservation(restaurant, DAY, time(12, 0), 9, large_group_alert=True)
    assert api["attendant"].post(f"{BASE}{other.pk}/seen/").status_code == 403
    seen = api["manager"].post(f"{BASE}{other.pk}/seen/")
    assert seen.status_code == 200 and seen.json()["large_group_seen"] is True
    past = make_reservation(restaurant, date(2020, 1, 6), time(12, 0), 2)
    assert api["attendant"].post(f"{BASE}{past.pk}/complete/").json()["status"] == "completed"


def test_foreign_reservation_404_on_every_route(restaurant, api):
    other = Restaurant.objects.create(name="Outra", slug="outra")
    foreign = make_reservation(other, DAY, time(12, 0), 2, status="pending")
    url = f"{BASE}{foreign.pk}/"
    admin = api["admin"]
    assert admin.get(url).status_code == 404
    assert admin.patch(url, body(), format="json").status_code == 404
    for action in ("approve", "decline", "cancel", "complete", "seen"):
        assert admin.post(f"{url}{action}/").status_code == 404, action
    foreign.refresh_from_db()
    assert foreign.status == "pending"
    assert admin.get(BASE, {"date": DAY.isoformat()}).json()["reservations"] == []


def test_unauthenticated_denied(restaurant):
    client = APIClient()
    r = make_reservation(restaurant, DAY, time(12, 0), 2)
    for response in (client.get(BASE, {"date": DAY.isoformat()}), client.post(BASE, body()),
                     client.get(f"{BASE}{r.pk}/"), client.get(BASE + "month/"),
                     client.get(BASE + "times/"), client.post(f"{BASE}{r.pk}/cancel/")):
        assert response.status_code in (401, 403)


def test_masked_phone_in_lists_full_in_detail(restaurant, api):
    r = make_reservation(restaurant, DAY, time(12, 0), 2, contact_phone="11987654321")
    listed = api["admin"].get(BASE, {"date": DAY.isoformat()}).json()["reservations"][0]
    assert "11987654321" not in str(listed) and "contact_phone" not in listed
    assert listed["contact_phone_masked"] != "11987654321"
    assert api["admin"].get(f"{BASE}{r.pk}/").json()["contact_phone"] == "11987654321"


def test_day_flags_out_of_rules_after_exception(restaurant, api):
    from apps.configuration.models import HoursVersion
    r = make_reservation(restaurant, DAY, time(12, 0), 2)
    forced = make_reservation(restaurant, DAY, time(19, 20), 2, forced=True,
                              forced_reasons=["off_grid", "outside_window"])
    version = HoursVersion.objects.get(restaurant=restaurant, status="published")
    DateException.objects.create(version=version, date=DAY, closed=True)
    rows = api["admin"].get(BASE, {"date": DAY.isoformat()}).json()["reservations"]
    by_id = {x["id"]: x for x in rows}
    assert by_id[r.pk]["out_of_rules"] is True and by_id[r.pk]["status"] == "confirmed"
    assert by_id[forced.pk]["out_of_rules"] is True  # closed was never forced
    r.refresh_from_db()
    assert r.status == "confirmed"


def test_out_of_rules_respects_forced_reasons(restaurant, api):
    forced = make_reservation(restaurant, DAY, time(19, 20), 2, forced=True,
                              forced_reasons=["off_grid", "outside_window"])
    plain = make_reservation(restaurant, DAY, time(19, 20), 2)
    done = make_reservation(restaurant, DAY, time(19, 20), 2, status="cancelled")
    rows = {x["id"]: x for x in api["admin"].get(BASE, {"date": DAY.isoformat()}
                                                 ).json()["reservations"]}
    assert rows[forced.pk]["out_of_rules"] is False
    assert rows[plain.pk]["out_of_rules"] is True
    assert rows[done.pk]["out_of_rules"] is False


def test_detail_can_flags_per_role_and_state(restaurant, api):
    pending = make_reservation(restaurant, DAY, time(12, 0), 2, status="pending")
    big = make_reservation(restaurant, DAY, time(12, 0), 9, large_group_alert=True)
    done = make_reservation(restaurant, DAY, time(12, 0), 2, status="declined")
    past = make_reservation(restaurant, date(2020, 1, 6), time(12, 0), 2)
    can = lambda role, r: api[role].get(f"{BASE}{r.pk}/").json()["can"]  # noqa: E731
    assert can("manager", pending) == {
        "edit": True, "approve": True, "decline": True, "cancel": True, "complete": False,
        "force": True, "seen": False}
    assert can("attendant", pending) == {
        "edit": True, "approve": False, "decline": False, "cancel": True, "complete": False,
        "force": False, "seen": False}
    assert can("admin", big)["seen"] is True and can("attendant", big)["seen"] is False
    assert not any(can("admin", done)[k] for k in ("edit", "cancel", "complete", "approve"))
    assert can("attendant", past)["complete"] is True
    detail = api["admin"].get(f"{BASE}{past.pk}/").json()
    assert detail["past_pending"] is False and detail["events"] == []
    stale = make_reservation(restaurant, date(2020, 1, 6), time(12, 0), 2, status="pending")
    assert api["admin"].get(f"{BASE}{stale.pk}/").json()["past_pending"] is True
    assert User.objects.filter(role="attendant").exists()


def test_party_size_strict(restaurant, api):
    for bad in ("abc", 4.5, True, [4], "", "-1", "4.5"):
        response = api["admin"].post(BASE, body(party_size=bad), format="json")
        assert response.status_code == 400, bad
        assert response.json()["detail"] in ("Informe a quantidade de pessoas.",
                                             "O número de pessoas deve estar entre 1 e 100.")
    assert api["admin"].post(BASE, body(party_size="abc"), format="json").json()[
        "detail"] == "Informe a quantidade de pessoas."
    ok = api["admin"].post(BASE, body(party_size="4"), format="json")
    assert ok.status_code == 201 and ok.json()["party_size"] == 4


def test_strict_date_time_month_formats(api):
    assert api["admin"].get(BASE, {"date": "2030-1-7"}).status_code == 400
    assert api["admin"].get(BASE + "month/", {"month": "2030-1"}).status_code == 400
    assert api["admin"].post(BASE, body(time="9:00"), format="json").status_code == 400
    assert api["admin"].post(BASE, body(time="12:15:00"), format="json").status_code == 400
    assert api["admin"].post(BASE, body(date="2030-1-7"), format="json").status_code == 400


def test_stray_value_error_is_not_a_400(restaurant, api, monkeypatch):
    def boom(*args, **kwargs):
        raise ValueError("secret Maria 11987654321")
    monkeypatch.setattr(svc, "create", boom)
    client = APIClient(raise_request_exception=False)
    client.force_authenticate(api["admin"].handler._force_user)
    assert client.post(BASE, body(), format="json").status_code == 500


def test_other_restaurant_excluded_from_month_list_and_counts(restaurant, api):
    other = Restaurant.objects.create(name="Outra", slug="outra")
    make_reservation(other, DAY, time(12, 0), 5, status="pending")
    make_reservation(other, DAY, time(12, 0), 6)
    month = api["admin"].get(BASE + "month/", {"month": "2030-01"}).json()["days"]
    assert all(d["people"] == 0 and d["pending"] == 0 for d in month)
    listed = api["admin"].get(BASE, {"status": "pending"}).json()
    assert listed["results"] == [] and listed["counts"]["pending"] == 0


def test_day_view_without_date_is_restaurant_local_today(restaurant, api):
    from zoneinfo import ZoneInfo

    from django.utils import timezone
    today = timezone.now().astimezone(ZoneInfo(restaurant.timezone)).date()
    response = api["attendant"].get(BASE)
    assert response.status_code == 200 and response.json()["date"] == today.isoformat()


def test_force_and_to_pending_accept_only_json_true(restaurant, api):
    payload = body(time="12:10", party_size=11)
    for value in ("true", 1, None, "1"):
        r = api["manager"].post(BASE, {**payload, "force": value}, format="json")
        assert r.status_code == 409, value
        r = api["attendant"].post(BASE, {**payload, "to_pending": value}, format="json")
        assert r.status_code == 409, value
    assert Reservation.objects.count() == 0
    ok = api["attendant"].post(BASE, {**body(party_size=11), "to_pending": True},
                               format="json")
    assert ok.status_code == 201 and ok.json()["status"] == "pending"
    pending = make_reservation(restaurant, DAY, time(12, 0), 11, status="pending")
    url = f"{BASE}{pending.pk}/approve/"
    assert api["manager"].post(url, {"force": "true"}, format="json").status_code == 409
    assert api["manager"].post(url, {"force": True}, format="json").status_code == 200


def test_times_endpoint_hides_past_and_too_soon_slots(restaurant, api):
    from datetime import datetime
    from unittest import mock
    from zoneinfo import ZoneInfo
    now = datetime(2030, 1, 7, 11, 30, tzinfo=ZoneInfo("America/Sao_Paulo"))
    with mock.patch("apps.reservations.api.views.timezone.now", return_value=now):
        times = api["admin"].get(BASE + "times/", {"date": DAY.isoformat()}).json()["times"]
    assert [t["time"] for t in times] == ["12:30", "19:00", "19:15", "19:30"]
