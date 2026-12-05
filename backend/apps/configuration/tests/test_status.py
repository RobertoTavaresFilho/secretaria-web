import pytest

URL = "/api/config/status/"
AREAS = ["hours", "reservation-rules", "menu", "knowledge"]
FALSE = {"published": False, "has_draft": False}


@pytest.mark.django_db
def test_status_reflects_publications(people, client_for):
    client = client_for(people["admin"])
    first = client.get(URL).json()
    assert first == {"profile_complete": False, "areas": {a: FALSE for a in AREAS},
                     "reservations_enabled": False, "whatsapp": "not_connected"}

    client.post("/api/config/hours/draft/")
    client.put("/api/config/hours/draft/", {"weekly": [
        {"weekday": 0, "opens_at": "12:00", "closes_at": "15:00"}], "exceptions": []},
        format="json")
    client.post("/api/config/hours/publish/")
    client.post("/api/config/menu/draft/")
    middle = client.get(URL).json()
    assert middle["areas"]["hours"] == {"published": True, "has_draft": False}
    assert middle["areas"]["menu"] == {"published": False, "has_draft": True}
    assert middle["reservations_enabled"] is False

    client.post("/api/config/reservation-rules/draft/")
    client.put("/api/config/reservation-rules/draft/", {
        "total_capacity": 80, "max_reservations_per_slot": 6, "slot_interval_minutes": 30,
        "booking_window_minutes": 120, "late_tolerance_minutes": 15}, format="json")
    client.post("/api/config/reservation-rules/publish/")

    assert client.get(URL).json()["reservations_enabled"] is True


@pytest.mark.django_db
def test_status_profile_complete(people, client_for):
    restaurant = people["admin"].restaurant
    restaurant.phone, restaurant.address, restaurant.cnpj = "11999990000", "Rua A", "11222333000181"
    restaurant.save()

    assert client_for(people["admin"]).get(URL).json()["profile_complete"] is True


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["manager", "attendant"])
def test_status_admin_only(people, client_for, role):
    assert client_for(people[role]).get(URL).status_code == 403


@pytest.mark.django_db
def test_status_ignores_other_tenants(people, client_for):
    foreign = client_for(people["foreign_admin"])
    foreign.post("/api/config/menu/draft/")
    foreign.put("/api/config/menu/draft/", {"categories": []}, format="json")
    assert foreign.post("/api/config/menu/publish/").status_code == 200
    foreign.post("/api/config/menu/draft/")
    foreign.post("/api/config/hours/draft/")

    status = client_for(people["admin"]).get(URL).json()

    assert status["areas"] == {a: FALSE for a in AREAS}
    assert client_for(people["foreign_admin"]).get(URL).json()["areas"]["menu"] == {
        "published": True, "has_draft": True}
