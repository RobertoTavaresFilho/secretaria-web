import pytest
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.tenants.models import Restaurant

PASSWORD = "Initial-password-123"


@pytest.fixture
def tenants(db):
    return (
        Restaurant.objects.create(name="Primeiro", slug="primeiro"),
        Restaurant.objects.create(name="Segundo", slug="segundo"),
    )


def make_user(email, tenant, role):
    return User.objects.create_user(
        email=email, password=PASSWORD, restaurant=tenant, role=role, is_active=True
    )


@pytest.fixture
def people(tenants):
    first, second = tenants
    return {
        "admin": make_user("admin@example.com", first, User.Role.ADMIN),
        "manager": make_user("manager@example.com", first, User.Role.MANAGER),
        "attendant": make_user("attendant@example.com", first, User.Role.ATTENDANT),
        "foreign_admin": make_user("foreign-admin@example.com", second, User.Role.ADMIN),
    }


@pytest.fixture
def client_for():
    def build(user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    return build
