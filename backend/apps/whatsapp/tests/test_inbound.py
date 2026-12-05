import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from django.db import connection as db_connection
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.whatsapp import graph, tasks
from apps.whatsapp.models import (
    Conversation,
    Customer,
    Message,
    WebhookEvent,
    WhatsAppConnection,
)
from apps.whatsapp.services import inbound, outbound
from apps.whatsapp.tests.factories import cloud_payload, status_item, text_message

WA = "5511999990001"
TS = str(int(time.time()) - 60)  # Meta sends Unix seconds as a string
LATER = str(int(TS) + 30)


@pytest.fixture
def fake_graph(settings):
    settings.WHATSAPP_FAKE_GRAPH = True
    graph.FakeGraphClient.sent = []
    return graph.FakeGraphClient


def make_connection(restaurant, status="active", welcome=""):
    conn = WhatsAppConnection(restaurant=restaurant, phone_number_id="PNID1", waba_id="W1",
                              display_phone="+55", status=status, welcome_message=welcome)
    conn.set_token("tok")
    conn.save()
    return conn


def store(restaurant, payload):
    """Persist the events of a Cloud API payload the way the webhook does."""
    events = []
    for item in inbound.split_payload(payload):
        events.append(WebhookEvent.objects.create(
            event_key=item["event_key"], phone_number_id=item["phone_number_id"],
            payload=item["payload"], restaurant=restaurant))
    return events


def msg_event(restaurant, message, name="Maria"):
    return store(restaurant, cloud_payload(messages=[message], names={message["from"]: name}))[0]


def status_event(restaurant, wamid, status, **extra):
    item = status_item(wamid, status)
    item.update(extra)
    return store(restaurant, cloud_payload(statuses=[item]))[0]


@pytest.fixture
def run(django_capture_on_commit_callbacks):
    def _run(event):
        with django_capture_on_commit_callbacks(execute=True):
            inbound.process_event(event)
        event.refresh_from_db()
        return event
    return _run


def test_inbound_text_creates_customer_conversation_message(tenants, fake_graph, run):
    restaurant = tenants[0]
    make_connection(restaurant)
    event = run(msg_event(restaurant, text_message("wamid.IN1", WA, "quero reservar", TS)))

    assert event.status == "processed"
    assert event.processed_at is not None
    customer = Customer.objects.get(restaurant=restaurant, wa_id=WA)
    assert customer.profile_name == "Maria"
    conv = Conversation.objects.get(customer=customer)
    assert conv.restaurant == restaurant
    assert conv.last_inbound_at == datetime.fromtimestamp(int(TS), tz=UTC)
    msg = Message.objects.get(provider_message_id="wamid.IN1")
    assert (msg.direction, msg.kind, msg.status, msg.text) == (
        "inbound", "text", "received", "quero reservar")
    assert msg.conversation == conv
    assert msg.restaurant == restaurant
    assert fake_graph.sent == []  # no welcome configured

    # Same customer again: same customer and conversation, profile name refreshed.
    run(msg_event(restaurant, text_message("wamid.IN2", WA, "oi", LATER), name="Maria S"))
    assert Customer.objects.filter(restaurant=restaurant).count() == 1
    assert Conversation.objects.count() == 1
    customer.refresh_from_db()
    assert customer.profile_name == "Maria S"
    assert Message.objects.filter(direction="inbound").count() == 2


def test_duplicate_wamid_marks_processed_without_new_message(tenants, fake_graph, run):
    restaurant = tenants[0]
    make_connection(restaurant)
    run(msg_event(restaurant, text_message("wamid.DUP", WA)))
    again = WebhookEvent.objects.create(
        event_key="msg:wamid.DUP#replay", phone_number_id="PNID1", restaurant=restaurant,
        payload=WebhookEvent.objects.get(event_key="msg:wamid.DUP").payload)
    assert run(again).status == "processed"
    assert Message.objects.filter(provider_message_id="wamid.DUP").count() == 1


def test_processed_event_is_not_processed_again(tenants, fake_graph, run):
    restaurant = tenants[0]
    make_connection(restaurant)
    event = run(msg_event(restaurant, text_message("wamid.ONCE", WA)))
    Message.objects.all().delete()
    run(event)
    assert Message.objects.count() == 0


def test_audio_and_image_saved_with_kind_and_media_id_without_download(
        tenants, fake_graph, run, monkeypatch):
    restaurant = tenants[0]
    make_connection(restaurant)
    monkeypatch.setattr(graph, "get_graph_client",
                        lambda c: pytest.fail("no Graph call expected"))
    messages = [
        {"id": "wamid.AU", "from": WA, "timestamp": TS, "type": "audio",
         "audio": {"id": "MEDIA-AUDIO", "mime_type": "audio/ogg", "voice": True}},
        {"id": "wamid.VO", "from": WA, "timestamp": TS, "type": "voice",
         "voice": {"id": "MEDIA-VOICE"}},
        {"id": "wamid.IM", "from": WA, "timestamp": TS, "type": "image",
         "image": {"id": "MEDIA-IMG", "mime_type": "image/jpeg"}},
        {"id": "wamid.LO", "from": WA, "timestamp": TS, "type": "location",
         "location": {"latitude": -23.5, "longitude": -46.6}},
        {"id": "wamid.RE", "from": WA, "timestamp": TS, "type": "reaction",
         "reaction": {"message_id": "x", "emoji": "+"}},
    ]
    for event in store(restaurant, cloud_payload(messages=messages)):
        run(event)
    got = {m.provider_message_id: (m.kind, m.media_id, m.text)
           for m in Message.objects.filter(direction="inbound")}
    assert got == {
        "wamid.AU": ("audio", "MEDIA-AUDIO", ""),
        "wamid.VO": ("audio", "MEDIA-VOICE", ""),
        "wamid.IM": ("image", "MEDIA-IMG", ""),
        "wamid.LO": ("location", "", ""),
        "wamid.RE": ("other", "", ""),
    }


def test_kind_map():
    assert inbound.KIND_MAP == {
        "text": "text", "audio": "audio", "voice": "audio", "image": "image",
        "document": "document", "location": "location", "sticker": "sticker",
    }


def test_first_message_activates_connecting_connection_and_flushes_pending(
        tenants, fake_graph, run):
    restaurant = tenants[0]
    conn = make_connection(restaurant, status="connecting")
    # A message left pending from before activation, inside the 24h window.
    customer = Customer.objects.create(restaurant=restaurant, wa_id="5511888880000")
    conv = Conversation.objects.create(restaurant=restaurant, customer=customer,
                                       last_inbound_at=timezone.now() - timedelta(hours=1))
    pending = outbound.queue_text(conv, "pendente")
    tasks.send_message(pending.id)
    assert Message.objects.get(pk=pending.pk).status == "pending"

    run(msg_event(restaurant, text_message("wamid.FIRST", WA)))

    conn.refresh_from_db()
    assert conn.status == "active"
    assert conn.activated_at is not None
    pending.refresh_from_db()
    assert pending.status == "sent"
    assert fake_graph.sent == [("5511888880000", "pendente")]
    assert AuditEvent.objects.filter(action="whatsapp.activated", restaurant=restaurant,
                                     target_id=str(conn.pk)).count() == 1


def test_first_message_on_connecting_connection_activates_and_sends_welcome(
        tenants, fake_graph, run):
    restaurant = tenants[0]
    conn = make_connection(restaurant, status="connecting", welcome="Olá! Bem-vindo.")
    customer = Customer.objects.create(restaurant=restaurant, wa_id="5511888880000")
    conv = Conversation.objects.create(restaurant=restaurant, customer=customer,
                                       last_inbound_at=timezone.now() - timedelta(hours=1))
    pending = outbound.queue_text(conv, "pendente")
    tasks.send_message(pending.id)
    assert fake_graph.sent == []

    run(msg_event(restaurant, text_message("wamid.PILOT", WA, timestamp=TS)))

    conn.refresh_from_db()
    assert conn.status == "active"
    welcome = Message.objects.get(is_welcome=True)
    assert welcome.status == "sent"
    assert welcome.conversation.customer.wa_id == WA
    pending.refresh_from_db()
    assert pending.status == "sent"
    assert sorted(fake_graph.sent) == sorted([("5511888880000", "pendente"),
                                              (WA, "Olá! Bem-vindo.")])


def test_inbound_on_failed_connection_is_saved_without_reactivation(tenants, fake_graph, run):
    restaurant = tenants[0]
    conn = make_connection(restaurant, status="failed", welcome="Bem-vindo!")
    event = run(msg_event(restaurant, text_message("wamid.F1", WA)))
    assert event.status == "processed"
    assert Message.objects.filter(direction="inbound", provider_message_id="wamid.F1").exists()
    conn.refresh_from_db()
    assert conn.status == "failed"
    assert fake_graph.sent == []
    assert not AuditEvent.objects.filter(action="whatsapp.activated").exists()
    # The welcome waits as pending until the connection is re-established.
    assert Message.objects.get(is_welcome=True).status == "pending"


def test_inbound_on_disconnected_connection_is_saved_and_nothing_sent(tenants, fake_graph, run):
    restaurant = tenants[0]
    conn = make_connection(restaurant, status="disconnected", welcome="Bem-vindo!")
    run(msg_event(restaurant, text_message("wamid.D1", WA)))
    assert Message.objects.filter(direction="inbound").count() == 1
    conn.refresh_from_db()
    assert conn.status == "disconnected"
    assert fake_graph.sent == []


def test_welcome_sent_once_on_first_message(tenants, fake_graph, run):
    restaurant = tenants[0]
    make_connection(restaurant, welcome="Olá! Sou a assistente.")
    run(msg_event(restaurant, text_message("wamid.W1", WA, timestamp=TS)))
    run(msg_event(restaurant, text_message("wamid.W2", WA, "de novo", LATER)))
    assert fake_graph.sent == [(WA, "Olá! Sou a assistente.")]
    welcome = Message.objects.get(is_welcome=True)
    assert welcome.status == "sent"
    assert welcome.direction == "outbound"


def test_no_welcome_without_text_and_no_retroactive_welcome(tenants, fake_graph, run):
    restaurant = tenants[0]
    conn = make_connection(restaurant, welcome="")
    run(msg_event(restaurant, text_message("wamid.N1", WA, timestamp=TS)))
    assert fake_graph.sent == []
    conn.welcome_message = "Agora tenho boas-vindas"
    conn.save()
    run(msg_event(restaurant, text_message("wamid.N2", WA, "oi de novo", LATER)))
    assert fake_graph.sent == []
    assert not Message.objects.filter(is_welcome=True).exists()


def _race(events):
    errors = []
    barrier = threading.Barrier(len(events))

    def work(event):
        try:
            barrier.wait()
            tasks.process_webhook_event(event.id)
        except Exception as exc:  # pragma: no cover - surfaced by the assertion below
            errors.append(exc)
        finally:
            db_connection.close()

    threads = [threading.Thread(target=work, args=(e,)) for e in events]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []


@pytest.mark.django_db(transaction=True)
def test_single_welcome_even_when_two_first_messages_race(fake_graph):
    from apps.tenants.models import Restaurant

    restaurant = Restaurant.objects.create(name="Corrida", slug="corrida")
    make_connection(restaurant, welcome="Bem-vindo!")
    events = store(restaurant, cloud_payload(messages=[
        text_message("wamid.R1", WA, "oi", TS), text_message("wamid.R2", WA, "tudo bem?", TS)]))
    if db_connection.vendor == "postgresql":
        _race(events)
    else:
        for event in events:
            tasks.process_webhook_event(event.id)
    assert Customer.objects.filter(restaurant=restaurant).count() == 1
    assert Conversation.objects.filter(restaurant=restaurant).count() == 1
    assert Message.objects.filter(direction="inbound").count() == 2
    assert Message.objects.filter(is_welcome=True).count() == 1
    assert fake_graph.sent == [(WA, "Bem-vindo!")]
    assert set(WebhookEvent.objects.values_list("status", flat=True)) == {"processed"}


def _outbound(restaurant, wamid, status="sent"):
    customer, _ = Customer.objects.get_or_create(restaurant=restaurant, wa_id=WA)
    conv = Conversation.objects.create(restaurant=restaurant, customer=customer)
    return Message.objects.create(restaurant=restaurant, conversation=conv,
                                  direction="outbound", text="x", status=status,
                                  provider_message_id=wamid)


def test_status_updates_delivered_read_failed(tenants, run):
    restaurant = tenants[0]
    make_connection(restaurant)
    msg = _outbound(restaurant, "wamid.S1")
    assert run(status_event(restaurant, "wamid.S1", "delivered")).status == "processed"
    msg.refresh_from_db()
    assert msg.status == "delivered"
    run(status_event(restaurant, "wamid.S1", "read"))
    msg.refresh_from_db()
    assert msg.status == "read"

    other = _outbound(restaurant, "wamid.S2")
    run(status_event(restaurant, "wamid.S2", "failed",
                     errors=[{"code": 131026, "title": "Message undeliverable " + "y" * 300}]))
    other.refresh_from_db()
    assert other.status == "failed"
    assert other.failure_reason.startswith("Message undeliverable")
    assert len(other.failure_reason) == 200


def test_failed_status_does_not_override_read(tenants, run):
    restaurant = tenants[0]
    msg = _outbound(restaurant, "wamid.S3", status="read")
    run(status_event(restaurant, "wamid.S3", "failed", errors=[{"title": "x"}]))
    msg.refresh_from_db()
    assert msg.status == "read"


def test_status_never_moves_backwards(tenants, run):
    restaurant = tenants[0]
    msg = _outbound(restaurant, "wamid.S4")
    run(status_event(restaurant, "wamid.S4", "read"))
    event = run(status_event(restaurant, "wamid.S4", "delivered"))
    assert event.status == "processed"
    msg.refresh_from_db()
    assert msg.status == "read"


def test_status_for_unknown_message_is_processed_quietly(tenants, run):
    restaurant = tenants[0]
    event = run(status_event(restaurant, "wamid.NOPE", "delivered"))
    assert event.status == "processed"
    assert event.processed_at is not None
    assert event.last_error == ""


def test_status_of_other_tenant_message_is_ignored(tenants, run):
    msg = _outbound(tenants[1], "wamid.T2")
    run(status_event(tenants[0], "wamid.T2", "read"))
    msg.refresh_from_db()
    assert msg.status == "sent"


def test_processing_failure_retries_then_marks_failed(tenants, monkeypatch):
    restaurant = tenants[0]
    event = msg_event(restaurant, text_message("wamid.BOOM", WA, "segredo do cliente"))
    calls = []

    def boom(ev):
        calls.append(ev.pk)
        raise ValueError("segredo do cliente")

    monkeypatch.setattr(inbound, "process_event", boom)
    tasks.process_webhook_event.apply(args=[event.id])  # eager: retries run inline
    event.refresh_from_db()
    assert len(calls) == 6  # first try + max_retries=5
    assert event.attempts == 6
    assert event.status == "failed"
    assert event.last_error.startswith("ValueError")
    assert "segredo" not in event.last_error
    assert len(event.last_error) <= 300


def test_processing_failure_then_success(tenants, monkeypatch, fake_graph):
    restaurant = tenants[0]
    make_connection(restaurant)
    event = msg_event(restaurant, text_message("wamid.FLAKY", WA))
    real = inbound.process_event
    state = {"n": 0}

    def flaky(ev):
        state["n"] += 1
        if state["n"] == 1:
            raise RuntimeError("transient")
        return real(ev)

    monkeypatch.setattr(inbound, "process_event", flaky)
    tasks.process_webhook_event.apply(args=[event.id])
    event.refresh_from_db()
    assert event.status == "processed"
    assert event.attempts == 1
    assert Message.objects.filter(provider_message_id="wamid.FLAKY").exists()


def test_retry_backoff_is_exponential_from_5s():
    assert [tasks.event_backoff(n) for n in range(5)] == [5, 10, 20, 40, 80]
    assert tasks.process_webhook_event.max_retries == 5


def test_error_after_event_committed_does_not_overwrite_processed(tenants, monkeypatch,
                                                                  fake_graph):
    """An error raised after process_event committed (e.g. by an on_commit dispatch) must not
    turn a processed event into failed."""
    restaurant = tenants[0]
    make_connection(restaurant)
    event = msg_event(restaurant, text_message("wamid.AFTER", WA))
    real = inbound.process_event

    def commits_then_raises(ev):
        real(ev)
        raise ConnectionError("broker down after commit")

    monkeypatch.setattr(inbound, "process_event", commits_then_raises)
    tasks.process_webhook_event.apply(args=[event.id])  # eager: retries run inline
    event.refresh_from_db()
    assert event.status == "processed"
    assert event.attempts == 0
    assert event.last_error == ""
    assert Message.objects.filter(provider_message_id="wamid.AFTER").count() == 1
