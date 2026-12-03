import pytest
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory
from rest_framework.exceptions import PermissionDenied

from apps.identity.models import User
from apps.tenants.context import get_current_tenant
from apps.tenants.models import Restaurant
from apps.tenants.querysets import TenantScopedQuerySet


@pytest.mark.django_db
def test_scoped_queryset_cannot_read_update_or_delete_another_tenant_user():
    first = Restaurant.objects.create(name="Primeiro", slug="primeiro")
    second = Restaurant.objects.create(name="Segundo", slug="segundo")
    own = User.objects.create_user("own@example.com", restaurant=first, is_active=True)
    foreign = User.objects.create_user("foreign@example.com", restaurant=second, is_active=True)
    scoped = TenantScopedQuerySet(User, using="default").for_user(own)

    assert list(scoped.values_list("id", flat=True)) == [own.id]
    assert not scoped.filter(pk=foreign.pk).exists()
    assert scoped.filter(pk=foreign.pk).update(is_active=False) == 0
    assert scoped.filter(pk=foreign.pk).delete()[0] == 0
    assert User.objects.filter(pk=foreign.pk).exists()


@pytest.mark.django_db
def test_scoped_queryset_fails_closed_without_authenticated_tenant():
    scoped = TenantScopedQuerySet(User, using="default").for_user(AnonymousUser())

    assert not scoped.exists()


@pytest.mark.django_db
def test_current_tenant_comes_from_authenticated_user_not_request_parameters():
    tenant = Restaurant.objects.create(name="Restaurante", slug="restaurante")
    user = User.objects.create_user("admin@example.com", restaurant=tenant, is_active=True)
    request = RequestFactory().get("/resource/?tenant_id=999", HTTP_X_TENANT_ID="999")
    request.user = user

    assert get_current_tenant(request) == tenant


def test_current_tenant_rejects_anonymous_request():
    request = RequestFactory().get("/resource/?tenant_id=1")
    request.user = AnonymousUser()

    with pytest.raises(PermissionDenied):
        get_current_tenant(request)
