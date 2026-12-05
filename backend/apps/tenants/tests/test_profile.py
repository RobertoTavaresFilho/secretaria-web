import pytest
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent
from apps.identity.models import User
from apps.tenants.models import Restaurant
from apps.tenants.validators import normalize_cnpj

PASSWORD = "Initial-password-123"
URL = "/api/restaurant/"


@pytest.fixture
def restaurant(db):
    return Restaurant.objects.create(name="Cantina", slug="cantina")


def client_for(restaurant, role):
    user = User.objects.create_user(
        email=f"{role}@example.com", password=PASSWORD, restaurant=restaurant,
        role=role, is_active=True,
    )
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_cnpj_normalization():
    assert normalize_cnpj("11.222.333/0001-81") == "11222333000181"
    for bad in ("11222333000182", "11111111111111", "123"):
        with pytest.raises(ValidationError):
            normalize_cnpj(bad)
    assert normalize_cnpj("") == ""


@pytest.mark.django_db
def test_admin_updates_profile_and_audit_lists_fields(restaurant):
    response = client_for(restaurant, "admin").patch(
        URL,
        {"phone": "85 99999-0000", "cnpj": "11.222.333/0001-81", "timezone": "America/Fortaleza"},
        format="json",
    )

    assert response.status_code == 200
    assert response.json()["cnpj"] == "11222333000181"
    restaurant.refresh_from_db()
    assert restaurant.timezone == "America/Fortaleza"
    event = AuditEvent.objects.get(action="restaurant.profile_updated")
    assert event.metadata == {"fields": ["cnpj", "phone", "timezone"]}


@pytest.mark.django_db
def test_invalid_timezone_is_rejected(restaurant):
    response = client_for(restaurant, "admin").patch(URL, {"timezone": "Mars/Base"}, format="json")

    assert response.status_code == 400
    restaurant.refresh_from_db()
    assert restaurant.timezone == "America/Sao_Paulo"
    assert not AuditEvent.objects.filter(action="restaurant.profile_updated").exists()


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["manager", "attendant"])
def test_profile_permissions(restaurant, role):
    client = client_for(restaurant, role)

    assert client.get(URL).status_code == 200
    assert client.patch(URL, {"phone": "123"}, format="json").status_code == 403
    restaurant.refresh_from_db()
    assert restaurant.phone == ""


@pytest.mark.django_db
def test_profile_complete_flag(restaurant):
    client = client_for(restaurant, "admin")
    assert client.get(URL).json()["profile_complete"] is False

    response = client.patch(
        URL,
        {"phone": "85 99999-0000", "address": "Rua A, 1", "cnpj": "11222333000181"},
        format="json",
    )

    assert response.json()["profile_complete"] is True
