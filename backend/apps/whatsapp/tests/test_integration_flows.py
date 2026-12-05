"""End-to-end flows against the fake Meta (spec success criterion 7).

Everything goes through the real entry points: signed webhook POST, Celery tasks (eager in
tests), the connect_whatsapp command and the fake Graph client.
"""
import io
import time

import pytest
from django.core import mail
from django.core.management import call_command

from apps.whatsapp import graph
from apps.whatsapp.graph import GraphError
from apps.whatsapp.models import Message, WebhookEvent, WhatsAppConnection
from apps.whatsapp.services import outbound
from apps.whatsapp.tests import factories

CUSTOMER = "5585912341234"
WELCOME = "Olá! Bem-vindo ao restaurante."


@pytest.fixture
def fake_meta(settings, monkeypatch):
    """Fake Graph client whose sends fail with the queued errors, then succeed."""
    settings.WHATSAPP_FAKE_GRAPH = True
    graph.FakeGraphClient.sent = []
    failures: list[GraphError] = []
    attempts: list[str] = []
    real_send = graph.FakeGraphClient.send_text

    def send_text(self, to, body):
        attempts.append(to)
        if failures:
            raise failures.pop(0)
        return real_send(self, to, body)

    monkeypatch.setattr(graph.FakeGraphClient, "send_text", send_text)
    return {"failures": failures, "attempts": attempts, "sent": graph.FakeGraphClient}


@pytest.fixture
def post_inbound(client, django_capture_on_commit_callbacks):
    """Signed webhook POST of one text message, running every on_commit callback."""
    counter = {"n": 0}

    def _post(body="oi"):
        counter["n"] += 1
        payload = factories.cloud_payload("PNID1", messages=[factories.text_message(
            f"wamid.IN{counter['n']}", wa_id=CUSTOMER, body=body,
            timestamp=str(int(time.time())))])
        with django_capture_on_commit_callbacks(execute=True):
            response = factories.signed_post(client, payload)
        assert response.status_code == 200
        return response
    return _post


def make_connection(restaurant, status="active"):
    conn = WhatsAppConnection(restaurant=restaurant, phone_number_id="PNID1", waba_id="W1",
                              display_phone="+55 11 3000-0000", status=status,
                              welcome_message=WELCOME)
    conn.set_token("token-antigo")
    conn.save()
    return conn


def welcome_message():
    return Message.objects.get(direction="outbound", is_welcome=True)


@pytest.mark.django_db
def test_credential_failure_then_reconnect_sends_pending_message(
        people, fake_meta, post_inbound, monkeypatch):
    restaurant = people["admin"].restaurant
    conn = make_connection(restaurant)
    fake_meta["failures"].append(GraphError("credential", 190, "Invalid OAuth token"))

    # 1. First message of a new customer: the welcome hits a credential error.
    post_inbound("oi")
    conn.refresh_from_db()
    assert conn.status == "failed"
    assert conn.failure_reason == outbound.CREDENTIAL_REASON
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [people["admin"].email]
    assert welcome_message().status == "pending"
    assert fake_meta["sent"].sent == []

    # 2. While failed, inbound messages are still recorded and nothing is sent.
    post_inbound("tem alguém aí?")
    conn.refresh_from_db()
    assert conn.status == "failed"
    assert Message.objects.filter(direction="inbound").count() == 2
    assert welcome_message().status == "pending"
    assert len(mail.outbox) == 1

    # 3. The team reconnects with a new token: connection goes back to connecting.
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "token-novo")
    call_command("connect_whatsapp", restaurant=restaurant.slug, phone_number_id="PNID1",
                 waba_id="W1", display_phone="+55 11 3000-0000", stdout=io.StringIO())
    conn.refresh_from_db()
    assert conn.status == "connecting"
    assert conn.get_token() == "token-novo"
    assert welcome_message().status == "pending"

    # 4. Next inbound activates the connection and flushes the pending welcome.
    post_inbound("voltou?")
    conn.refresh_from_db()
    assert conn.status == "active"
    welcome = welcome_message()
    assert welcome.status == "sent"
    assert welcome.provider_message_id.startswith("wamid.fake-")
    assert fake_meta["sent"].sent == [(CUSTOMER, WELCOME)]
    assert Message.objects.filter(direction="outbound").count() == 1
    assert len(mail.outbox) == 1
    assert set(WebhookEvent.objects.values_list("status", flat=True)) == {"processed"}


@pytest.mark.django_db
def test_temporary_failure_then_success_through_send_task(tenants, fake_meta, post_inbound):
    conn = make_connection(tenants[0])
    fake_meta["failures"].append(GraphError("temporary", 131000, "Something went wrong"))

    post_inbound("oi")  # webhook -> process task -> welcome queued -> send task (eager retry)

    welcome = welcome_message()
    assert welcome.status == "sent"
    assert welcome.attempts == 1
    assert welcome.failure_reason == ""
    assert fake_meta["attempts"] == [CUSTOMER, CUSTOMER]
    assert fake_meta["sent"].sent == [(CUSTOMER, WELCOME)]
    conn.refresh_from_db()
    assert conn.status == "active"
