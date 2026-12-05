import threading

import pytest
from django.db import IntegrityError, connection, transaction

from apps.audit.models import AuditEvent
from apps.configuration.areas.base import get_area
from apps.configuration.models import ReservationRulesVersion
from apps.configuration.services import versioning

URL = "/api/config/reservation-rules/"

RULES = {
    "total_capacity": 80,
    "max_reservations_per_slot": 6,
    "slot_interval_minutes": 30,
    "booking_window_minutes": 120,
    "late_tolerance_minutes": 15,
}


def publish_rules(client, content):
    assert client.post(f"{URL}draft/").status_code in (200, 201)
    assert client.put(f"{URL}draft/", content, format="json").status_code == 200
    response = client.post(f"{URL}publish/")
    assert response.status_code == 200, response.json()
    return response.json()["number"]


@pytest.mark.django_db
def test_first_draft_starts_empty_and_publish_requires_all_rules(people, client_for):
    client = client_for(people["admin"])

    created = client.post(f"{URL}draft/")

    assert created.status_code == 201
    assert created.json()["content"] == dict.fromkeys(RULES)
    response = client.post(f"{URL}publish/")
    assert response.status_code == 400
    assert len(response.json()["errors"]) == 5
    assert "Preencha capacidade total." in response.json()["errors"]
    assert client.get(URL).json()["published"] is None


@pytest.mark.django_db
def test_publish_promotes_draft_and_archives_previous(people, client_for):
    client = client_for(people["admin"])

    assert publish_rules(client, RULES) == 1
    assert publish_rules(client, {**RULES, "total_capacity": 100}) == 2

    first, second = ReservationRulesVersion.objects.order_by("number")
    assert first.status == "archived"
    assert second.status == "published"
    assert second.published_by == people["admin"]
    event = AuditEvent.objects.filter(action="config.published").first()
    assert event.metadata == {
        "area": "reservation-rules", "previous_number": 1, "number": 2,
        "added": 0, "changed": 1, "removed": 0,
    }
    assert AuditEvent.objects.filter(action="config.draft_created").count() == 2


@pytest.mark.django_db
def test_new_draft_copies_published_content(people, client_for):
    client = client_for(people["admin"])
    publish_rules(client, RULES)

    response = client.post(f"{URL}draft/")

    assert response.status_code == 201
    assert response.json()["content"] == RULES
    assert response.json()["changes"] == {"added": 0, "changed": 0, "removed": 0}
    again = client.post(f"{URL}draft/")
    assert again.status_code == 200
    assert ReservationRulesVersion.objects.filter(status="draft").count() == 1


@pytest.mark.django_db
def test_draft_never_visible_as_published(people, client_for):
    client = client_for(people["admin"])
    publish_rules(client, RULES)
    client.post(f"{URL}draft/")

    saved = client.put(f"{URL}draft/", {**RULES, "total_capacity": 999}, format="json")

    assert saved.json()["changes"] == {"added": 0, "changed": 1, "removed": 0}
    body = client.get(URL).json()
    assert body["published"] == RULES
    assert body["version"]["number"] == 1
    assert body["has_draft"] is True


@pytest.mark.django_db
def test_discard_keeps_published(people, client_for):
    client = client_for(people["admin"])
    publish_rules(client, RULES)
    client.post(f"{URL}draft/")
    client.put(f"{URL}draft/", {**RULES, "total_capacity": 5}, format="json")

    assert client.delete(f"{URL}draft/").status_code == 204

    assert client.get(f"{URL}draft/").status_code == 404
    body = client.get(URL).json()
    assert body["published"] == RULES
    assert body["has_draft"] is False
    assert AuditEvent.objects.filter(
        action="config.draft_discarded", metadata__area="reservation-rules"
    ).exists()


@pytest.mark.django_db
def test_publish_without_changes_is_rejected(people, client_for):
    client = client_for(people["admin"])
    publish_rules(client, RULES)
    client.post(f"{URL}draft/")

    response = client.post(f"{URL}publish/")

    assert response.status_code == 400
    assert response.json()["detail"] == "Não há alterações para publicar."
    assert ReservationRulesVersion.objects.filter(status="published").count() == 1
    assert ReservationRulesVersion.objects.filter(status="draft").count() == 1


@pytest.mark.django_db
def test_single_draft_constraint(tenants):
    restaurant = tenants[0]
    ReservationRulesVersion.objects.create(restaurant=restaurant, status="draft")

    with pytest.raises(IntegrityError), transaction.atomic():
        ReservationRulesVersion.objects.create(restaurant=restaurant, status="draft")


@pytest.mark.django_db
def test_history_lists_published_and_archived_newest_first(people, client_for):
    client = client_for(people["admin"])
    publish_rules(client, RULES)
    publish_rules(client, {**RULES, "late_tolerance_minutes": 10})
    client.post(f"{URL}draft/")

    listing = client.get(f"{URL}versions/").json()

    assert [(item["number"], item["status"]) for item in listing] == [
        (2, "published"), (1, "archived"),
    ]
    detail = client.get(f"{URL}versions/1/").json()
    assert detail["number"] == 1
    assert detail["content"] == RULES
    assert detail["published_by"] == "admin@example.com"


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="requires PostgreSQL row locks")
def test_concurrent_publish_keeps_single_published_version(people):
    area = get_area("reservation-rules")
    admin = people["admin"]
    versioning.start_draft(area, admin)
    versioning.save_draft(area, admin, RULES)
    barrier = threading.Barrier(2)
    outcomes = []

    def publish():
        try:
            barrier.wait()
            outcomes.append(versioning.publish_draft(area, admin).number)
        except versioning.NoDraft:
            outcomes.append("no-draft")
        finally:
            connection.close()

    threads = [threading.Thread(target=publish) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(outcomes, key=str) == [1, "no-draft"]
    assert ReservationRulesVersion.objects.filter(status="published").count() == 1
