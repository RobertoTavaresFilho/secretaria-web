import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent

AREAS = ["reservation-rules", "hours", "menu", "knowledge"]

CONTENT = {
    "reservation-rules": {
        "total_capacity": 80,
        "max_reservations_per_slot": 6,
        "slot_interval_minutes": 30,
        "booking_window_minutes": 120,
        "late_tolerance_minutes": 15,
    },
    "hours": {
        "weekly": [{"weekday": 0, "opens_at": "12:00", "closes_at": "15:00"}],
        "exceptions": [],
    },
    "menu": {"categories": [{"key": None, "name": "Bebidas", "position": 0, "items": [
        {"key": None, "name": "Suco", "description": "", "price_cents": 900, "position": 0}]}]},
    "knowledge": {"sections": {"location": "Centro"},
                  "faqs": [{"key": None, "question": "Aceita cartão?", "answer": "Sim.",
                            "position": 0}]},
}


def routes(area):
    base = f"/api/config/{area}/"
    return [
        ("get", base),
        ("post", f"{base}draft/"),
        ("get", f"{base}draft/"),
        ("put", f"{base}draft/"),
        ("delete", f"{base}draft/"),
        ("post", f"{base}publish/"),
        ("get", f"{base}versions/"),
        ("get", f"{base}versions/1/"),
    ]


def call(client, method, url):
    return getattr(client, method)(url, {}, format="json")


def publish(client, area):
    client.post(f"/api/config/{area}/draft/")
    assert client.put(f"/api/config/{area}/draft/", CONTENT[area], format="json").status_code == 200
    assert client.post(f"/api/config/{area}/publish/").status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize("area", AREAS)
def test_initial_state_get_works(people, client_for, area):
    response = client_for(people["admin"]).get(f"/api/config/{area}/")

    assert response.status_code == 200
    assert response.json() == {"published": None, "version": None, "has_draft": False}


@pytest.mark.django_db
@pytest.mark.parametrize("area", AREAS)
def test_attendant_gets_403_everywhere(people, client_for, area):
    client = client_for(people["attendant"])

    for method, url in routes(area):
        assert call(client, method, url).status_code == 403, (method, url)

    denied = AuditEvent.objects.filter(action="authorization.denied", actor=people["attendant"])
    assert denied.count() == len(routes(area))


@pytest.mark.django_db
@pytest.mark.parametrize("area", AREAS)
def test_manager_reads_published_only(people, client_for, area):
    publish(client_for(people["admin"]), area)
    client = client_for(people["manager"])

    response = client.get(f"/api/config/{area}/")
    assert response.status_code == 200
    assert response.json()["version"]["number"] == 1
    for method, url in routes(area)[1:]:
        assert call(client, method, url).status_code == 403, (method, url)


@pytest.mark.django_db
@pytest.mark.parametrize("area", AREAS)
def test_foreign_tenant_content_not_visible(people, client_for, area):
    publish(client_for(people["foreign_admin"]), area)
    client = client_for(people["admin"])

    body = client.get(f"/api/config/{area}/").json()
    assert body["published"] is None
    assert body["has_draft"] is False
    assert client.get(f"/api/config/{area}/versions/1/").status_code == 404
    assert client.get(f"/api/config/{area}/versions/").json() == []
    assert client.get(f"/api/config/{area}/draft/").status_code == 404


@pytest.mark.django_db
def test_unknown_area_404(people, client_for):
    client = client_for(people["admin"])

    assert client.get("/api/config/unknown/").status_code == 404
    assert client.post("/api/config/unknown/draft/").status_code == 404
    assert client.post("/api/config/unknown/publish/").status_code == 404


@pytest.mark.django_db
def test_anonymous_cannot_read_configuration(tenants):
    assert APIClient().get("/api/config/reservation-rules/").status_code in (401, 403)
