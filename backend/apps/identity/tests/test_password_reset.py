import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.tenants.models import Restaurant


@pytest.fixture
def client(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.DEFAULT_FROM_EMAIL = "no-reply@secretaria.local"
    return APIClient()


@pytest.mark.django_db
def test_password_reset_response_does_not_reveal_account_existence(client):
    tenant = Restaurant.objects.create(name="Restaurante", slug="restaurante")
    User.objects.create_user(
        email="user@example.com", password="Initial-password-123", restaurant=tenant, is_active=True
    )

    existing = client.post("/api/auth/password-reset/", {"email": "user@example.com"}, format="json")
    missing = client.post("/api/auth/password-reset/", {"email": "missing@example.com"}, format="json")

    assert existing.status_code == missing.status_code == 200
    assert existing.json() == missing.json()
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_password_reset_confirm_changes_password_once(client):
    tenant = Restaurant.objects.create(name="Restaurante", slug="restaurante")
    user = User.objects.create_user(
        email="user@example.com", password="Initial-password-123", restaurant=tenant, is_active=True
    )
    client.post("/api/auth/password-reset/", {"email": user.email}, format="json")
    message = mail.outbox[-1].body
    uid, token_with_text = message.split("/confirm/")[1].split("/", 1)
    token = token_with_text.split()[0]

    result = client.post(
        "/api/auth/password-reset/confirm/",
        {"uid": uid, "token": token, "password": "New-safe-password-123"},
        format="json",
    )

    assert result.status_code == 200, result.json()
    user.refresh_from_db()
    assert user.check_password("New-safe-password-123")
    rejected = client.post(
        "/api/auth/password-reset/confirm/",
        {"uid": uid, "token": token, "password": "Another-safe-password-123"},
        format="json",
    )
    assert rejected.status_code == 400
