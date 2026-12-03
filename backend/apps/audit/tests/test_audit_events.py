import json

import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.identity.models import User
from apps.identity.services.invitations import accept_invitation
from apps.tenants.models import Restaurant

PASSWORD = "Initial-password-123"
SECRETS = (PASSWORD, "csrftoken", "sessionid")


@pytest.fixture
def setup(db, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    first = Restaurant.objects.create(name="Primeiro", slug="primeiro")
    second = Restaurant.objects.create(name="Segundo", slug="segundo")

    def make(email, tenant, role):
        return User.objects.create_user(
            email=email, password=PASSWORD, restaurant=tenant, role=role, is_active=True
        )

    return {
        "first": first,
        "second": second,
        "admin": make("admin@example.com", first, User.Role.ADMIN),
        "manager": make("manager@example.com", first, User.Role.MANAGER),
        "attendant": make("attendant@example.com", first, User.Role.ATTENDANT),
        "foreign_admin": make("fadmin@example.com", second, User.Role.ADMIN),
    }


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def assert_no_secrets(event):
    blob = json.dumps(event.metadata)
    for secret in SECRETS:
        assert secret not in blob


@pytest.mark.django_db
def test_record_event_drops_metadata_outside_allowlist(setup):
    event = record_event(
        actor=setup["admin"], tenant=setup["first"], action="employee.updated",
        target_type="user", target_id=setup["attendant"].pk,
        metadata={"role": "manager", "password": PASSWORD, "token": "abc", "cookie": "x"},
    )

    assert event.metadata == {"role": "manager"}
    assert event.result == AuditEvent.Result.SUCCESS
    assert event.created_at is not None


@pytest.mark.django_db
def test_audit_events_are_append_only(setup):
    event = record_event(actor=setup["admin"], tenant=setup["first"], action="employee.updated",
                         target_type="user", target_id=1)

    event.action = "tampered"
    with pytest.raises(PermissionError):
        event.save()
    with pytest.raises(PermissionError):
        event.delete()
    with pytest.raises(PermissionError):
        AuditEvent.objects.filter(pk=event.pk).update(action="tampered")
    with pytest.raises(PermissionError):
        AuditEvent.objects.filter(pk=event.pk).delete()
    assert AuditEvent.objects.get(pk=event.pk).action == "employee.updated"


@pytest.mark.django_db
def test_employee_update_is_audited(setup):
    target = setup["attendant"]
    client_for(setup["admin"]).patch(
        f"/api/employees/{target.pk}/", {"role": "manager"}, format="json"
    )

    event = AuditEvent.objects.get(action="employee.updated")
    assert event.actor == setup["admin"]
    assert event.restaurant == setup["first"]
    assert event.target_type == "user" and event.target_id == str(target.pk)
    assert event.metadata == {"fields": ["role"], "role": "manager", "previous_role": "attendant"}


@pytest.mark.django_db
def test_invitation_created_and_accepted_are_audited_without_token(setup):
    response = client_for(setup["admin"]).post(
        "/api/auth/invitations/", {"email": "new@example.com", "role": "attendant"}, format="json"
    )
    assert response.status_code == 201
    token = mail.outbox[0].body.split("?token=")[1].split()[0]

    accept_invitation(token=token, password="A-safe-password-123")

    created = AuditEvent.objects.get(action="invitation.created")
    accepted = AuditEvent.objects.get(action="invitation.accepted")
    assert created.actor == setup["admin"] and created.restaurant == setup["first"]
    assert accepted.restaurant == setup["first"]
    assert accepted.actor.email == "new@example.com"
    for event in (created, accepted):
        assert token not in json.dumps(event.metadata)
        assert "A-safe-password-123" not in json.dumps(event.metadata)


@pytest.mark.django_db
def test_session_revocation_is_audited(setup):
    target = setup["attendant"]
    client_for(setup["admin"]).post(f"/api/employees/{target.pk}/revoke-sessions/")

    event = AuditEvent.objects.get(action="session.revoked")
    assert event.actor == setup["admin"]
    assert event.target_id == str(target.pk)
    assert_no_secrets(event)


@pytest.mark.django_db
def test_login_and_logout_are_audited_without_session_secrets(setup):
    client = APIClient(enforce_csrf_checks=True)
    token = client.get("/api/auth/csrf/").cookies["csrftoken"].value
    client.post("/api/auth/login/", {"email": "manager@example.com", "password": PASSWORD},
                format="json", HTTP_X_CSRFTOKEN=token)
    session_key = client.cookies["sessionid"].value
    client.post("/api/auth/logout/", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)

    for action in ("session.login", "session.logout"):
        event = AuditEvent.objects.get(action=action)
        assert event.actor == setup["manager"]
        assert event.restaurant == setup["first"]
        assert session_key not in json.dumps(event.metadata)
        assert_no_secrets(event)


@pytest.mark.django_db
def test_denied_sensitive_action_records_denial_and_no_success_event(setup):
    target = setup["attendant"]
    response = client_for(setup["manager"]).patch(
        f"/api/employees/{target.pk}/", {"is_active": False}, format="json"
    )

    assert response.status_code == 403
    assert not AuditEvent.objects.filter(result=AuditEvent.Result.SUCCESS).exists()
    denied = AuditEvent.objects.get(action="authorization.denied")
    assert denied.result == AuditEvent.Result.DENIED
    assert denied.actor == setup["manager"]
    assert denied.restaurant == setup["first"]


@pytest.mark.django_db
def test_only_admin_reads_audit_events_of_own_tenant(setup):
    record_event(actor=setup["admin"], tenant=setup["first"], action="employee.updated",
                 target_type="user", target_id=1)
    record_event(actor=setup["foreign_admin"], tenant=setup["second"], action="employee.updated",
                 target_type="user", target_id=2)

    url = "/api/audit-events/?tenant_id=%d" % setup["second"].pk
    response = client_for(setup["admin"]).get(url)
    assert response.status_code == 200
    assert {item["actorId"] for item in response.json()} == {setup["admin"].pk}

    assert client_for(setup["manager"]).get("/api/audit-events/").status_code == 403
    post = client_for(setup["admin"]).post("/api/audit-events/", {}, format="json")
    assert post.status_code == 405
