import pytest
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.tenants.models import Restaurant


@pytest.fixture
def credentials(db):
    tenant = Restaurant.objects.create(name="Restaurante", slug="restaurante")
    User.objects.create_user(
        email="user@example.com", password="Initial-password-123", restaurant=tenant,
        role=User.Role.ADMIN, is_active=True,
    )
    return {"email": "user@example.com", "password": "Initial-password-123"}


def csrf_login(client, credentials):
    response = client.get("/api/auth/csrf/")
    csrf_token = response.cookies["csrftoken"].value
    return client.post(
        "/api/auth/login/", credentials, format="json", HTTP_X_CSRFTOKEN=csrf_token
    )


@pytest.mark.django_db
def test_login_returns_identity_and_http_only_session_cookie(credentials, settings):
    client = APIClient(enforce_csrf_checks=True)

    response = csrf_login(client, credentials)

    assert response.status_code == 200
    assert response.json()["email"] == credentials["email"]
    assert response.cookies[settings.SESSION_COOKIE_NAME]["httponly"] is True
    assert client.get("/api/auth/me/").status_code == 200


@pytest.mark.django_db
def test_invalid_credentials_have_same_generic_response(credentials):
    client = APIClient(enforce_csrf_checks=True)
    csrf_login(client, credentials)
    wrong_password = client.post(
        "/api/auth/login/", {"email": credentials["email"], "password": "wrong"},
        format="json", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )
    missing_user = client.post(
        "/api/auth/login/", {"email": "missing@example.com", "password": "wrong"},
        format="json", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )

    assert wrong_password.status_code == missing_user.status_code == 400
    assert wrong_password.json() == missing_user.json()


@pytest.mark.django_db
def test_login_requires_csrf(credentials):
    client = APIClient(enforce_csrf_checks=True)
    response = client.post("/api/auth/login/", credentials, format="json")

    assert response.status_code == 403


@pytest.mark.django_db
def test_login_is_rate_limited_per_client_even_with_rotating_forwarded_for(credentials):
    client = APIClient()
    statuses = [
        client.post(
            "/api/auth/login/", {"email": credentials["email"], "password": "wrong"},
            format="json", HTTP_X_FORWARDED_FOR=f"203.0.113.{attempt}",
        ).status_code
        for attempt in range(11)
    ]

    assert statuses[:10] == [400] * 10
    assert statuses[10] == 429


@pytest.mark.django_db
def test_login_is_rate_limited_per_account_across_addresses(credentials):
    client = APIClient()
    statuses = [
        client.post(
            "/api/auth/login/", {"email": credentials["email"].upper(), "password": "wrong"},
            format="json", REMOTE_ADDR=f"198.51.100.{attempt}",
        ).status_code
        for attempt in range(21)
    ]

    assert 429 not in statuses[:20]
    assert statuses[20] == 429
