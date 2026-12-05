import pytest

from apps.configuration.areas.base import Changes, diff, get_area
from apps.configuration.models import ReservationRulesVersion

URL = "/api/config/reservation-rules/"

RULES = {
    "total_capacity": 80,
    "max_reservations_per_slot": 6,
    "slot_interval_minutes": 30,
    "booking_window_minutes": 120,
    "late_tolerance_minutes": 15,
}


@pytest.fixture
def area():
    return get_area("reservation-rules")


def test_flatten_keeps_only_filled_fields(area):
    content = {**dict.fromkeys(RULES), "total_capacity": 80, "late_tolerance_minutes": 0}

    assert area.flatten(content) == {"total_capacity": 80, "late_tolerance_minutes": 0}


def test_diff_counts_added_changed_and_removed(area):
    old = {**RULES, "late_tolerance_minutes": None}
    new = {**RULES, "total_capacity": 90, "booking_window_minutes": None}

    assert diff(old, new, area) == Changes(added=1, changed=1, removed=1)
    assert diff(None, RULES, area).as_dict() == {"added": 5, "changed": 0, "removed": 0}
    assert diff(RULES, RULES, area).is_empty


@pytest.mark.django_db
def test_publish_errors_name_each_missing_or_zero_rule(area, tenants):
    version = ReservationRulesVersion(
        restaurant=tenants[0], **{**RULES, "slot_interval_minutes": 0, "total_capacity": None}
    )

    assert area.publish_errors(version) == [
        "Preencha capacidade total.",
        "Preencha intervalo entre horários.",
    ]
    version.total_capacity = 80
    version.slot_interval_minutes = 30
    assert area.publish_errors(version) == []


@pytest.mark.django_db
def test_copy_and_write_replace_whole_content(area, tenants):
    source = ReservationRulesVersion.objects.create(restaurant=tenants[0], status="published",
                                                    number=1, **RULES)
    target = ReservationRulesVersion.objects.create(restaurant=tenants[0], status="draft")

    area.copy(source, target)
    target.refresh_from_db()
    assert area.serialize(target) == RULES

    area.write(target, {"total_capacity": 10})
    target.refresh_from_db()
    assert area.serialize(target) == {**dict.fromkeys(RULES), "total_capacity": 10}


@pytest.mark.django_db
def test_put_rejects_negative_or_non_integer_values_and_keeps_draft(people, client_for):
    client = client_for(people["admin"])
    client.post(f"{URL}draft/")
    client.put(f"{URL}draft/", RULES, format="json")

    bad = client.put(f"{URL}draft/", {**RULES, "total_capacity": -1,
                                      "late_tolerance_minutes": "abc"}, format="json")

    assert bad.status_code == 400
    assert set(bad.json()) == {"total_capacity", "late_tolerance_minutes"}
    assert client.get(f"{URL}draft/").json()["content"] == RULES
