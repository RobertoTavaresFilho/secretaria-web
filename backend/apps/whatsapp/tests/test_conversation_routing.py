"""Inbound routing to the human queue and exclusion of automation during human handling."""
import time
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.whatsapp import graph, tasks
from apps.whatsapp.models import Conversation, ConversationEvent, Message, WhatsAppConnection
from apps.whatsapp.services import conversations as svc
from apps.whatsapp.services import outbound
from apps.whatsapp.tests import factories

S = Conversation.Status
CUSTOMER = "5585912341234"
WELCOME = "Olá! Bem-vindo ao restaurante."
WINDOW_TEXT = ("Fora da janela de 24h do WhatsApp: só é possível responder depois que o "
               "cliente mandar uma nova mensagem.")


@pytest.fixture
def fake_graph(settings):
    settings.WHATSAPP_FAKE_GRAPH = True
    graph.FakeGraphClient.sent = []
    return graph.FakeGraphClient


@pytest.fixture
def connection(people):
    conn = WhatsAppConnection(restaurant=people["admin"].restaurant, phone_number_id="PNID1",
                              waba_id="W1", display_phone="+55 11 3000-0000", status="active",
                              welcome_message=WELCOME)
    conn.set_token("tok")
    conn.save()
    return conn


@pytest.fixture
def post(client, django_capture_on_commit_callbacks):
    """Signed webhook POST of one message, running every on_commit callback."""
    counter = {"n": 0}

    def _post(message=None):
        counter["n"] += 1
        if message is None:
            message = factories.text_message(f"wamid.IN{counter['n']}", wa_id=CUSTOMER,
                                             body="segredo", timestamp=str(int(time.time())))
        payload = factories.cloud_payload("PNID1", messages=[message])
        with django_capture_on_commit_callbacks(execute=True):
            response = factories.signed_post(client, payload)
        assert response.status_code == 200
        return Conversation.objects.get(customer__wa_id=CUSTOMER)
    return _post


def image_message(wamid):
    return {"id": wamid, "from": CUSTOMER, "timestamp": str(int(time.time())),
            "type": "image", "image": {"id": "MEDIA1", "mime_type": "image/jpeg"}}


def test_inbound_text_routes_conversation_to_queue(connection, fake_graph, post):
    conv = post()
    assert conv.status == S.WAITING_HUMAN
    assert conv.handoff_reason == svc.REASON_NO_AUTOMATION
    assert conv.waiting_since is not None
    events = ConversationEvent.objects.filter(conversation=conv, kind="handoff")
    assert events.count() == 1

    # A second message while waiting does not create another hand-off.
    post()
    assert ConversationEvent.objects.filter(conversation=conv, kind="handoff").count() == 1


def test_duplicate_wamid_is_not_routed_again(connection, fake_graph, post):
    message = factories.text_message("wamid.DUP", wa_id=CUSTOMER, timestamp=str(int(time.time())))
    conv = post(message)
    Conversation.objects.filter(pk=conv.pk).update(status=S.CLOSED)
    post(message)
    conv.refresh_from_db()
    assert conv.status == S.CLOSED


def test_inbound_reopens_closed_conversation_into_queue(connection, fake_graph, post):
    conv = post()
    old_since = timezone.now() - timedelta(days=2)
    Conversation.objects.filter(pk=conv.pk).update(status=S.CLOSED, waiting_since=old_since,
                                                   handoff_reason="antigo")
    conv = post(image_message("wamid.IMG1"))
    assert conv.status == S.WAITING_HUMAN
    assert conv.handoff_reason == svc.REASONS_BY_KIND["image"]
    assert conv.waiting_since > old_since
    assert ConversationEvent.objects.filter(conversation=conv, kind="handoff").count() == 2


def test_welcome_still_sent_while_waiting(connection, fake_graph, post):
    conv = post()
    assert conv.status == S.WAITING_HUMAN
    welcome = Message.objects.get(is_welcome=True)
    assert welcome.status == Message.Status.SENT
    assert fake_graph.sent == [(CUSTOMER, WELCOME)]


def test_automatic_message_cancelled_when_conversation_is_human(
        connection, fake_graph, post, people, monkeypatch):
    monkeypatch.setattr(outbound, "_dispatch", lambda message_id: None)
    conv = post()  # welcome queued, its dispatch never ran
    monkeypatch.undo()
    welcome = Message.objects.get(is_welcome=True)
    assert welcome.status == Message.Status.PENDING
    svc.assume(conv.pk, people["attendant"])

    tasks.send_message(welcome.id)

    welcome.refresh_from_db()
    assert welcome.status == Message.Status.CANCELLED
    assert fake_graph.sent == []


def test_human_reply_sent_and_counts_as_activity(
        connection, fake_graph, post, people, django_capture_on_commit_callbacks):
    attendant = people["attendant"]
    conv = post()
    svc.assume(conv.pk, attendant)
    old = timezone.now() - timedelta(minutes=45)
    Conversation.objects.filter(pk=conv.pk).update(last_human_activity_at=old, alert_level=1)
    fake_graph.sent = []

    with django_capture_on_commit_callbacks(execute=True):
        reply = svc.queue_human_reply(conv.pk, attendant, "  Temos mesa às 20h.  ")

    reply.refresh_from_db()
    assert reply.sent_by == attendant
    assert reply.direction == "outbound" and not reply.is_welcome
    assert reply.status == Message.Status.SENT
    assert fake_graph.sent == [(CUSTOMER, reply.text)]
    conv.refresh_from_db()
    assert conv.last_human_activity_at > old
    assert conv.alert_level == 0
    audit = AuditEvent.objects.get(action="conversation.replied")
    assert audit.actor == attendant
    assert (audit.target_type, audit.target_id) == ("conversation", str(conv.pk))
    assert "Temos mesa" not in str(audit.metadata)


def test_human_reply_is_sent_even_if_conversation_left_human(
        connection, fake_graph, post, people):
    attendant = people["attendant"]
    conv = post()
    svc.assume(conv.pk, attendant)
    fake_graph.sent = []
    reply = svc.queue_human_reply(conv.pk, attendant, "Até logo")  # dispatch not run yet
    svc.close(conv.pk, attendant)

    tasks.send_message(reply.id)

    reply.refresh_from_db()
    assert reply.status == Message.Status.SENT
    assert fake_graph.sent == [(CUSTOMER, "Até logo")]


def test_human_reply_requires_assignee_window_and_text(connection, fake_graph, post, people):
    attendant, manager = people["attendant"], people["manager"]
    conv = post()
    outbound_before = Message.objects.filter(direction="outbound").count()

    with pytest.raises(svc.ConversationConflict) as not_assumed:
        svc.queue_human_reply(conv.pk, attendant, "oi")
    assert not_assumed.value.detail == "Assuma a conversa para responder."

    svc.assume(conv.pk, attendant)
    with pytest.raises(svc.ConversationConflict) as other:
        svc.queue_human_reply(conv.pk, manager, "oi")
    assert other.value.detail == "Outra pessoa está atendendo esta conversa."

    with pytest.raises(ValueError, match="^Escreva uma mensagem.$"):
        svc.queue_human_reply(conv.pk, attendant, "   ")
    with pytest.raises(ValueError, match="^A mensagem pode ter no máximo 4096 caracteres.$"):
        svc.queue_human_reply(conv.pk, attendant, "a" * 4097)

    Conversation.objects.filter(pk=conv.pk).update(
        last_inbound_at=timezone.now() - timedelta(hours=25))
    with pytest.raises(ValueError) as window:
        svc.queue_human_reply(conv.pk, attendant, "oi")
    assert str(window.value) == WINDOW_TEXT

    with pytest.raises(Conversation.DoesNotExist):
        svc.queue_human_reply(conv.pk, people["foreign_admin"], "oi")

    assert Message.objects.filter(direction="outbound").count() == outbound_before
    assert not AuditEvent.objects.filter(action="conversation.replied").exists()
