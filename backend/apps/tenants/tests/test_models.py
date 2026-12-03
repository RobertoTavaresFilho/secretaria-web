import pytest
from django.db import IntegrityError, transaction

from apps.tenants.models import Restaurant


@pytest.mark.django_db
def test_restaurant_stores_name_slug_and_active_status():
    restaurant = Restaurant.objects.create(name="Casa do Norte", slug="casa-do-norte")

    assert restaurant.name == "Casa do Norte"
    assert restaurant.slug == "casa-do-norte"
    assert restaurant.status == Restaurant.Status.ACTIVE
    assert restaurant.created_at is not None


@pytest.mark.django_db
def test_restaurant_slug_is_unique():
    Restaurant.objects.create(name="Casa 1", slug="casa")

    with pytest.raises(IntegrityError), transaction.atomic():
        Restaurant.objects.create(name="Casa 2", slug="casa")
