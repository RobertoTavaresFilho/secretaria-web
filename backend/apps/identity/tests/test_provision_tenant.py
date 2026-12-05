from io import StringIO

import pytest
from django.core import mail
from django.core.management import CommandError, call_command

from apps.audit.models import AuditEvent
from apps.identity.models import User
from apps.identity.services.provisioning import provision_tenant
from apps.tenants.models import Restaurant


@pytest.fixture(autouse=True)
def email_backend(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.FRONTEND_URL = "http://localhost:5173"


@pytest.mark.django_db
def test_provision_creates_tenant_and_admin_without_usable_password():
    admin = provision_tenant(name="Cantina", slug="cantina", admin_email="Dono@Example.com")

    assert admin.email == "dono@example.com"
    assert admin.role == User.Role.ADMIN
    assert admin.is_active is True
    assert admin.has_usable_password() is False
    assert admin.is_staff is False and admin.is_superuser is False
    assert admin.restaurant == Restaurant.objects.get(slug="cantina")
    assert "/redefinir-senha/confirmar/" in mail.outbox[-1].body
    assert mail.outbox[-1].to == ["dono@example.com"]
    event = AuditEvent.objects.get(action="tenant.provisioned")
    assert event.restaurant == admin.restaurant and event.actor is None


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("slug", "email"),
    [("cantina", "novo@example.com"), ("outro", "DONO@example.com")],
)
def test_provision_rejects_existing_slug_or_email_and_changes_nothing(slug, email):
    provision_tenant(name="Cantina", slug="cantina", admin_email="dono@example.com")

    with pytest.raises(ValueError):
        provision_tenant(name="Outro", slug=slug, admin_email=email)

    assert Restaurant.objects.count() == 1
    assert User.objects.count() == 1


@pytest.mark.django_db
def test_management_command_provisions_and_reports_without_secrets():
    out = StringIO()

    call_command("provision_tenant", "--name", "Cantina", "--slug", "cantina",
                 "--admin-email", "dono@example.com", stdout=out)

    assert User.objects.filter(email="dono@example.com", role="admin").exists()
    assert "dono@example.com" in out.getvalue()
    assert "/redefinir-senha/confirmar/" not in out.getvalue()


@pytest.mark.django_db
def test_management_command_fails_cleanly_on_duplicate():
    provision_tenant(name="Cantina", slug="cantina", admin_email="dono@example.com")

    with pytest.raises(CommandError):
        call_command("provision_tenant", "--name", "X", "--slug", "cantina",
                     "--admin-email", "x@example.com", stdout=StringIO())


@pytest.mark.django_db
def test_provision_tenant_sets_timezone():
    call_command("provision_tenant", "--name", "A", "--slug", "a",
                 "--admin-email", "a@example.com", "--timezone", "America/Manaus",
                 stdout=StringIO())
    call_command("provision_tenant", "--name", "B", "--slug", "b",
                 "--admin-email", "b@example.com", stdout=StringIO())

    assert Restaurant.objects.get(slug="a").timezone == "America/Manaus"
    assert Restaurant.objects.get(slug="b").timezone == "America/Sao_Paulo"

    with pytest.raises(CommandError):
        call_command("provision_tenant", "--name", "C", "--slug", "c",
                     "--admin-email", "c@example.com", "--timezone", "Mars/Base",
                     stdout=StringIO())
    assert not Restaurant.objects.filter(slug="c").exists()
