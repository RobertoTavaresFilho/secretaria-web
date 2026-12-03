import re

import pytest
from django.core import mail

from apps.identity.models import User
from apps.identity.services.invitations import create_invitation
from apps.identity.services.password_reset import request_password_reset
from apps.tenants.models import Restaurant


@pytest.fixture
def tenant(db, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.FRONTEND_URL = "https://app.example.test/"
    return Restaurant.objects.create(name="Restaurante", slug="restaurante")


def test_invitation_email_links_to_frontend_accept_page(tenant):
    _invitation, token = create_invitation(tenant=tenant, email="new@example.com", role="attendant")

    assert f"https://app.example.test/aceitar-convite?token={token}" in mail.outbox[-1].body


def test_password_reset_email_links_to_frontend_confirm_page(tenant):
    User.objects.create_user("user@example.com", password="Initial-password-123",
                             restaurant=tenant, is_active=True)

    request_password_reset("user@example.com")

    assert re.search(r"https://app\.example\.test/redefinir-senha/confirmar/[\w-]+/[\w-]+\b",
                     mail.outbox[-1].body)
