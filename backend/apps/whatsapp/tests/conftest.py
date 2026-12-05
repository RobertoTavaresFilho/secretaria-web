import pytest

from apps.tenants.models import Restaurant


@pytest.fixture
def tenants(db):
    return (
        Restaurant.objects.create(name="Primeiro", slug="primeiro"),
        Restaurant.objects.create(name="Segundo", slug="segundo"),
    )


@pytest.fixture
def people(tenants):
    from apps.identity.models import User

    first, second = tenants

    def make(email, tenant, role):
        return User.objects.create_user(email=email, password="Initial-password-123",
                                        restaurant=tenant, role=role, is_active=True)

    return {
        "admin": make("admin@example.com", first, User.Role.ADMIN),
        "manager": make("manager@example.com", first, User.Role.MANAGER),
        "attendant": make("attendant@example.com", first, User.Role.ATTENDANT),
        "foreign_admin": make("foreign-admin@example.com", second, User.Role.ADMIN),
    }


@pytest.fixture
def client_for():
    from rest_framework.test import APIClient

    def build(user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    return build
