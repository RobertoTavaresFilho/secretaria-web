import pytest

from apps.tenants.models import Restaurant


@pytest.fixture
def tenants(db):
    return (
        Restaurant.objects.create(name="Primeiro", slug="primeiro"),
        Restaurant.objects.create(name="Segundo", slug="segundo"),
    )
