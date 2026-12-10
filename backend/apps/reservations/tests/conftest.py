import pytest

from apps.identity.models import User
from apps.reservations.tests.factories import publish_hours, publish_rules
from apps.tenants.models import Restaurant


@pytest.fixture
def restaurant(db):
    restaurant = Restaurant.objects.create(name="Casa", slug="casa")
    publish_hours(restaurant)
    publish_rules(restaurant)
    return restaurant


@pytest.fixture
def people(restaurant):
    def make(email, role):
        return User.objects.create_user(email=email, password="Initial-password-123",
                                        restaurant=restaurant, role=role, is_active=True)
    return {"admin": make("a@example.com", User.Role.ADMIN),
            "manager": make("m@example.com", User.Role.MANAGER),
            "attendant": make("t@example.com", User.Role.ATTENDANT)}
