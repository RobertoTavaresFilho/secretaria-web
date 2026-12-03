import pytest
from django.db import IntegrityError, transaction

from apps.identity.models import User
from apps.tenants.models import Restaurant


@pytest.fixture
def restaurant(db):
    return Restaurant.objects.create(name="Restaurante", slug="restaurante")


@pytest.mark.django_db
def test_user_email_is_normalized_and_unique_case_insensitively(restaurant):
    User.objects.create_user(
        email="  Ana@Example.com ", password="test-pass", restaurant=restaurant
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user(
            email="ana@example.COM", password="test-pass", restaurant=restaurant
        )

    assert User.objects.get().email == "ana@example.com"


@pytest.mark.django_db
def test_user_requires_a_restaurant():
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user(email="ana@example.com", password="test-pass")


@pytest.mark.django_db
def test_user_password_is_hashed(restaurant):
    user = User.objects.create_user(
        email="ana@example.com", password="strong-password", restaurant=restaurant
    )

    assert user.password != "strong-password"
    assert user.check_password("strong-password")
