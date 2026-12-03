from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.identity.models import Invitation, User
from apps.identity.services.invitations import accept_invitation, create_invitation
from apps.tenants.models import Restaurant


@pytest.fixture
def tenant(db, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.DEFAULT_FROM_EMAIL = "no-reply@secretaria.local"
    return Restaurant.objects.create(name="Restaurante", slug="restaurante")


@pytest.mark.django_db
def test_invitation_accepts_once_and_creates_user_in_invited_tenant(tenant):
    invitation, token = create_invitation(
        tenant=tenant, email="Staff@example.com", role=User.Role.ATTENDANT
    )

    user = accept_invitation(token=token, password="A-safe-password-123")

    assert user.email == "staff@example.com"
    assert user.restaurant == tenant
    assert user.role == User.Role.ATTENDANT
    assert user.is_active is True
    assert user.check_password("A-safe-password-123")
    assert mail.outbox[0].to == ["staff@example.com"]
    with pytest.raises(ValueError):
        accept_invitation(token=token, password="Another-safe-password-123")
    invitation.refresh_from_db()
    assert invitation.consumed_at is not None


@pytest.mark.django_db
@pytest.mark.parametrize("state", ["expired", "revoked", "consumed"])
def test_invitation_cannot_be_used_when_expired_revoked_or_consumed(tenant, state):
    invitation, token = create_invitation(
        tenant=tenant, email=f"{state}@example.com", role=User.Role.MANAGER
    )
    if state == "expired":
        invitation.expires_at = timezone.now() - timedelta(seconds=1)
    elif state == "revoked":
        invitation.revoked_at = timezone.now()
    else:
        invitation.consumed_at = timezone.now()
    invitation.save(update_fields=["expires_at", "revoked_at", "consumed_at"])

    with pytest.raises(ValueError):
        accept_invitation(token=token, password="A-safe-password-123")

    assert not User.objects.filter(email=invitation.email).exists()


@pytest.mark.django_db
def test_invitation_rejects_invalid_role(tenant):
    with pytest.raises(ValueError):
        create_invitation(tenant=tenant, email="admin@example.com", role=User.Role.ADMIN)


@pytest.mark.django_db
def test_invitation_token_is_not_stored_in_plain_text(tenant):
    invitation, token = create_invitation(
        tenant=tenant, email="staff@example.com", role=User.Role.ATTENDANT
    )

    assert token not in invitation.token_digest
    assert invitation.token_digest


@pytest.mark.django_db
def test_only_tenant_admin_can_send_invitation_and_client_cannot_select_tenant(tenant):
    other = Restaurant.objects.create(name="Outro", slug="outro")
    admin = User.objects.create_user(
        email="admin@example.com", password="Initial-password-123", restaurant=tenant,
        role=User.Role.ADMIN, is_active=True,
    )
    manager = User.objects.create_user(
        email="manager@example.com", password="Initial-password-123", restaurant=tenant,
        role=User.Role.MANAGER, is_active=True,
    )
    client = APIClient()
    client.force_authenticate(manager)
    denied = client.post(
        "/api/auth/invitations/", {"email": "staff@example.com", "role": "attendant"}, format="json"
    )
    assert denied.status_code == 403

    client.force_authenticate(admin)
    response = client.post(
        "/api/auth/invitations/",
        {"email": "staff@example.com", "role": "attendant", "tenant_id": other.pk},
        format="json",
    )
    assert response.status_code == 201
    assert Invitation.objects.get(email="staff@example.com").restaurant == tenant


@pytest.mark.django_db
@pytest.mark.parametrize("weak_password", ["123456789012", "password1234", "aaaaaaaaaaaa"])
def test_invitation_acceptance_rejects_weak_password(tenant, weak_password):
    invitation, token = create_invitation(
        tenant=tenant, email="weak@example.com", role=User.Role.ATTENDANT
    )

    response = APIClient().post(
        "/api/auth/invitations/accept/", {"token": token, "password": weak_password},
        format="json",
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "A senha não atende aos critérios mínimos."}
    assert not User.objects.filter(email="weak@example.com").exists()
    invitation.refresh_from_db()
    assert invitation.consumed_at is None


@pytest.mark.django_db
def test_accepting_second_tenant_invitation_for_existing_account_returns_400(tenant):
    other = Restaurant.objects.create(name="Outro", slug="outro")
    _first, first_token = create_invitation(
        tenant=tenant, email="shared@example.com", role=User.Role.ATTENDANT
    )
    second, second_token = create_invitation(
        tenant=other, email="shared@example.com", role=User.Role.MANAGER
    )
    client = APIClient()
    accepted = client.post(
        "/api/auth/invitations/accept/",
        {"token": first_token, "password": "A-safe-password-123"}, format="json",
    )

    response = client.post(
        "/api/auth/invitations/accept/",
        {"token": second_token, "password": "Another-safe-password-123"}, format="json",
    )

    assert accepted.status_code == 200
    assert response.status_code == 400
    assert response.json() == {"detail": "Convite inválido ou expirado."}
    assert User.objects.get(email="shared@example.com").restaurant == tenant
    second.refresh_from_db()
    assert second.consumed_at is None
