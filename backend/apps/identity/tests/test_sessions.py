import pytest
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.tenants.models import Restaurant


@pytest.fixture
def user(db):
    tenant = Restaurant.objects.create(name="Restaurante", slug="restaurante")
    return User.objects.create_user(
        email="user@example.com", password="Initial-password-123", restaurant=tenant,
        role=User.Role.ADMIN, is_active=True,
    )


def authenticate(client, csrf=True):
    response = client.get("/api/auth/csrf/")
    headers = {"HTTP_X_CSRFTOKEN": response.cookies["csrftoken"].value} if csrf else {}
    return client.post(
        "/api/auth/login/",
        {"email": "user@example.com", "password": "Initial-password-123"},
        format="json",
        **headers,
    )


@pytest.mark.django_db
def test_new_login_invalidates_the_previous_session(user):
    old_client = APIClient(enforce_csrf_checks=True)
    new_client = APIClient(enforce_csrf_checks=True)
    assert authenticate(old_client).status_code == 200
    assert old_client.get("/api/auth/me/").status_code == 200

    assert authenticate(new_client).status_code == 200

    assert old_client.get("/api/auth/me/").status_code != 200
    assert new_client.get("/api/auth/me/").status_code == 200


@pytest.mark.django_db
def test_logout_invalidates_current_session(user):
    client = APIClient(enforce_csrf_checks=True)
    assert authenticate(client).status_code == 200
    csrf_token = client.cookies["csrftoken"].value

    response = client.post("/api/auth/logout/", format="json", HTTP_X_CSRFTOKEN=csrf_token)

    assert response.status_code == 200
    assert client.get("/api/auth/me/").status_code != 200
