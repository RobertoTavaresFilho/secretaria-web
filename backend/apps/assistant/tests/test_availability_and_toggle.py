import pytest
from django.test import override_settings

from apps.assistant.availability import assistant_active, assistant_available
from apps.audit.models import AuditEvent
from apps.whatsapp.api.panel import _message_payload
from apps.whatsapp.models import Conversation, Customer, Message, WhatsAppConnection

BASE = "/api/whatsapp/"
UNAVAILABLE = "Respostas automáticas indisponíveis neste servidor."


def make_connection(restaurant, **extra):
    conn = WhatsAppConnection(restaurant=restaurant, phone_number_id="PNID1", waba_id="W1",
                              display_phone="+55 11 3000-0000", status="active", **extra)
    conn.set_token("token-123")
    conn.save()
    return conn


@pytest.mark.parametrize("key,fake,expected", [("", False, False), ("sk-x", False, True),
                                               ("", True, True)])
def test_available_with_key_or_fake(key, fake, expected):
    with override_settings(ANTHROPIC_API_KEY=key, ASSISTANT_FAKE=fake):
        assert assistant_available() is expected


@pytest.mark.django_db
def test_active_requires_enabled_connection(tenants):
    first, second = tenants
    with override_settings(ANTHROPIC_API_KEY="", ASSISTANT_FAKE=True):
        assert assistant_active(first) is False  # sem conexão
        conn = make_connection(first)
        assert assistant_active(first) is False  # desligado
        conn.assistant_enabled = True
        conn.save()
        assert assistant_active(first) is True
        assert assistant_active(second) is False
    with override_settings(ANTHROPIC_API_KEY="", ASSISTANT_FAKE=False):
        assert assistant_active(first) is False  # servidor sem IA


@pytest.mark.django_db
@override_settings(ANTHROPIC_API_KEY="", ASSISTANT_FAKE=True)
def test_admin_enables_assistant_and_audit_recorded(people, tenants, client_for):
    make_connection(tenants[0])
    client = client_for(people["admin"])

    response = client.patch(f"{BASE}settings/", {"assistant_enabled": True}, format="json")
    assert response.status_code == 200
    assert response.json()["assistant_enabled"] is True
    event = AuditEvent.objects.get(action="whatsapp.assistant_enabled")
    assert event.metadata == {} and event.result == AuditEvent.Result.SUCCESS

    response = client.patch(f"{BASE}settings/", {"assistant_enabled": False}, format="json")
    assert response.json()["assistant_enabled"] is False
    assert AuditEvent.objects.filter(action="whatsapp.assistant_disabled").count() == 1
    assert not WhatsAppConnection.objects.get().assistant_enabled


@pytest.mark.django_db
@override_settings(ANTHROPIC_API_KEY="", ASSISTANT_FAKE=True)
def test_manager_cannot_toggle_assistant(people, tenants, client_for):
    make_connection(tenants[0])
    client = client_for(people["manager"])

    response = client.patch(f"{BASE}settings/", {"assistant_enabled": True}, format="json")
    assert response.status_code == 403
    assert not WhatsAppConnection.objects.get().assistant_enabled
    assert AuditEvent.objects.filter(action="authorization.denied",
                                     result=AuditEvent.Result.DENIED).count() == 1
    assert not AuditEvent.objects.filter(action="whatsapp.assistant_enabled").exists()


@pytest.mark.django_db
@override_settings(ANTHROPIC_API_KEY="", ASSISTANT_FAKE=False)
def test_enable_rejected_when_unavailable(people, tenants, client_for):
    make_connection(tenants[0])
    response = client_for(people["admin"]).patch(
        f"{BASE}settings/", {"assistant_enabled": True}, format="json")
    assert response.status_code == 400
    assert response.json() == {"detail": UNAVAILABLE}
    assert not WhatsAppConnection.objects.get().assistant_enabled


@pytest.mark.django_db
def test_overview_reports_assistant_flags(people, tenants, client_for):
    make_connection(tenants[0], assistant_enabled=True)
    client = client_for(people["admin"])
    with override_settings(ANTHROPIC_API_KEY="", ASSISTANT_FAKE=False):
        body = client.get(f"{BASE}").json()
        assert body["assistant_enabled"] is True and body["assistant_available"] is False
    with override_settings(ANTHROPIC_API_KEY="sk-x", ASSISTANT_FAKE=False):
        assert client.get(f"{BASE}").json()["assistant_available"] is True


@pytest.mark.django_db
def test_overview_without_connection_has_flags(people, client_for):
    body = client_for(people["admin"]).get(f"{BASE}").json()
    assert body["assistant_enabled"] is False and "assistant_available" in body


@pytest.mark.django_db
def test_message_payload_has_transcript(tenants):
    customer = Customer.objects.create(restaurant=tenants[0], wa_id="5585912341234")
    conversation = Conversation.objects.create(restaurant=tenants[0], customer=customer)
    message = Message.objects.create(restaurant=tenants[0], conversation=conversation,
                                     direction="inbound", kind="audio", transcript="oi, tudo bem")
    assert _message_payload(message)["transcript"] == "oi, tudo bem"


@pytest.mark.django_db
@pytest.mark.parametrize("status,expected", [
    ("active", True), ("connecting", True), ("disconnected", False), ("failed", False)])
@override_settings(ANTHROPIC_API_KEY="", ASSISTANT_FAKE=True)
def test_active_requires_usable_connection_status(tenants, status, expected):
    first, _ = tenants
    conn = make_connection(first)
    conn.assistant_enabled = True
    conn.status = status
    conn.save()
    assert assistant_active(first) is expected
