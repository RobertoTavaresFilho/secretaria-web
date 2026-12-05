from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone

from apps.identity.models import User
from apps.whatsapp import graph
from apps.whatsapp.graph import GraphError
from apps.whatsapp.models import Conversation, Customer, Message, WhatsAppConnection
from apps.whatsapp.services import outbound
from apps.whatsapp.tasks import send_message


class ScriptedClient:
    """Fake Graph client: raises `error` if set, otherwise returns a wamid."""

    calls: list = []
    error: GraphError | None = None
    closed = 0

    def __init__(self):
        pass

    def send_text(self, to, body):
        ScriptedClient.calls.append((to, body))
        if ScriptedClient.error:
            raise ScriptedClient.error
        return f"wamid.{len(ScriptedClient.calls)}"

    def close(self):
        ScriptedClient.closed += 1


@pytest.fixture
def graph_stub(monkeypatch):
    ScriptedClient.calls = []
    ScriptedClient.error = None
    ScriptedClient.closed = 0
    monkeypatch.setattr(graph, "get_graph_client", lambda connection: ScriptedClient())
    return ScriptedClient


def make_connection(restaurant, status="active"):
    conn = WhatsAppConnection(restaurant=restaurant, phone_number_id="111", waba_id="w",
                              display_phone="+55", status=status)
    conn.set_token("tok")
    conn.save()
    return conn


def make_conversation(restaurant, last_inbound_hours_ago=1, wa_id="5511999990000"):
    customer = Customer.objects.create(restaurant=restaurant, wa_id=wa_id)
    last = (None if last_inbound_hours_ago is None
            else timezone.now() - timedelta(hours=last_inbound_hours_ago))
    return Conversation.objects.create(restaurant=restaurant, customer=customer,
                                       last_inbound_at=last)


@pytest.fixture
def setup(tenants, graph_stub):
    restaurant = tenants[0]
    conn = make_connection(restaurant)
    conv = make_conversation(restaurant)
    return restaurant, conn, conv


def queue(conv, text="Olá", capture=None):
    if capture:
        with capture(execute=True):
            return outbound.queue_text(conv, text)
    return outbound.queue_text(conv, text)


def test_send_success_marks_sent_with_wamid(setup, graph_stub,
                                            django_capture_on_commit_callbacks):
    _, _, conv = setup
    msg = queue(conv, capture=django_capture_on_commit_callbacks)
    msg.refresh_from_db()
    assert msg.direction == "outbound"
    assert msg.status == "sent"
    assert msg.provider_message_id == "wamid.1"
    assert msg.sent_at is not None
    assert graph_stub.calls == [("5511999990000", "Olá")]
    assert graph_stub.closed == 1


def test_queue_text_creates_pending_and_schedules_on_commit(setup, graph_stub,
                                                            django_capture_on_commit_callbacks):
    _, _, conv = setup
    with django_capture_on_commit_callbacks() as callbacks:
        msg = outbound.queue_text(conv, "Oi", is_welcome=True)
    assert len(callbacks) == 1
    msg.refresh_from_db()
    assert msg.status == "pending"
    assert msg.is_welcome is True
    assert msg.provider_message_id is None
    assert graph_stub.calls == []


@pytest.mark.parametrize("status", ["connecting", "failed", "disconnected"])
def test_not_active_keeps_pending_and_does_not_call_graph(tenants, graph_stub, status):
    make_connection(tenants[0], status=status)
    conv = make_conversation(tenants[0])
    msg = outbound.queue_text(conv, "Oi")
    send_message(msg.id)
    msg.refresh_from_db()
    assert msg.status == "pending"
    assert graph_stub.calls == []


def test_no_connection_keeps_pending(tenants, graph_stub):
    conv = make_conversation(tenants[0])
    msg = outbound.queue_text(conv, "Oi")
    send_message(msg.id)
    msg.refresh_from_db()
    assert msg.status == "pending"
    assert graph_stub.calls == []


@pytest.mark.parametrize("hours", [25, None])
def test_outside_24h_window_marks_not_sent_window(tenants, graph_stub, hours):
    make_connection(tenants[0])
    conv = make_conversation(tenants[0], last_inbound_hours_ago=hours)
    msg = outbound.queue_text(conv, "Oi")
    send_message(msg.id)
    msg.refresh_from_db()
    assert msg.status == "not_sent_window"
    assert graph_stub.calls == []


def test_temporary_error_retries_then_fails(setup, graph_stub):
    _, _, conv = setup
    graph_stub.error = GraphError("temporary", 131000, "boom")
    msg = outbound.queue_text(conv, "Oi")
    for expected in range(1, 7):
        assert outbound.deliver(msg.id) is True
        msg.refresh_from_db()
        assert msg.status == "pending"
        assert msg.attempts == expected
    assert outbound.deliver(msg.id, exhausted=True) is False
    msg.refresh_from_db()
    assert msg.status == "failed"
    assert msg.attempts == 7
    assert msg.failure_reason == "Falha temporária persistente na Meta."


def test_temporary_error_task_retries_with_backoff(setup, graph_stub, monkeypatch):
    _, _, conv = setup
    graph_stub.error = GraphError("temporary", None, "boom")
    msg = outbound.queue_text(conv, "Oi")
    send_message.apply(args=[msg.id])  # eager: retries run inline until exhausted
    msg.refresh_from_db()
    assert msg.status == "failed"
    assert msg.attempts == 7
    assert len(graph_stub.calls) == 7


def test_backoff_is_exponential_from_10s_with_jitter():
    for retries in range(6):
        base = 10 * 2 ** retries
        delay = outbound.backoff(retries)
        assert base <= delay <= base * 1.25


def test_message_error_fails_only_that_message(setup, graph_stub):
    _, conn, conv = setup
    graph_stub.error = GraphError("message", 131026, "Message undeliverable " + "x" * 300)
    msg = outbound.queue_text(conv, "Oi")
    send_message(msg.id)
    msg.refresh_from_db()
    assert msg.status == "failed"
    assert msg.failure_reason.startswith("Message undeliverable")
    assert len(msg.failure_reason) == 200
    conn.refresh_from_db()
    assert conn.status == "active"


def test_credential_error_fails_connection_once_and_keeps_pending(setup, graph_stub):
    restaurant, conn, conv = setup
    User.objects.create_user(email="a@x.com", password="x", restaurant=restaurant,
                             role=User.Role.ADMIN, is_active=True)
    graph_stub.error = GraphError("credential", 190, "Invalid OAuth token")
    msgs = [outbound.queue_text(conv, f"m{i}") for i in range(3)]
    for m in msgs:
        send_message(m.id)
    conn.refresh_from_db()
    assert conn.status == "failed"
    assert len(mail.outbox) == 1
    for m in msgs:
        m.refresh_from_db()
        assert m.status == "pending"
    # after the first failure the connection is not active: Graph is not called again
    assert len(graph_stub.calls) == 1


def test_flush_pending_sends_after_reactivation_only_inside_window(
        tenants, graph_stub, django_capture_on_commit_callbacks):
    restaurant = tenants[0]
    conn = make_connection(restaurant, status="connecting")
    inside = make_conversation(restaurant, 1, wa_id="551111")
    outside = make_conversation(restaurant, 30, wa_id="552222")
    m_in = outbound.queue_text(inside, "dentro")
    m_out = outbound.queue_text(outside, "fora")
    send_message(m_in.id)
    send_message(m_out.id)
    assert Message.objects.filter(status="pending").count() == 2
    WhatsAppConnection.objects.filter(pk=conn.pk).update(status="active")
    conn.refresh_from_db()
    with django_capture_on_commit_callbacks(execute=True):
        assert outbound.flush_pending(conn) == 2
    m_in.refresh_from_db()
    m_out.refresh_from_db()
    assert m_in.status == "sent"
    assert m_out.status == "not_sent_window"


def test_flush_pending_dispatches_only_on_commit(tenants, graph_stub,
                                                django_capture_on_commit_callbacks):
    conn = make_connection(tenants[0])
    msg = outbound.queue_text(make_conversation(tenants[0]), "Oi")
    with django_capture_on_commit_callbacks() as callbacks:
        assert outbound.flush_pending(conn) == 1
    assert len(callbacks) == 1
    msg.refresh_from_db()
    assert msg.status == "pending"
    assert graph_stub.calls == []


def test_flush_pending_ignores_other_tenants(tenants, graph_stub):
    conn = make_connection(tenants[0])
    other = make_conversation(tenants[1])
    outbound.queue_text(other, "x")
    assert outbound.flush_pending(conn) == 0


def test_send_is_idempotent_for_already_sent_message(setup, graph_stub):
    _, _, conv = setup
    msg = outbound.queue_text(conv, "Oi")
    send_message(msg.id)
    send_message(msg.id)
    msg.refresh_from_db()
    assert msg.status == "sent"
    assert len(graph_stub.calls) == 1


def _broker_down(monkeypatch):
    def boom(message_id):
        raise ConnectionError("amqp://user:pass@broker down")

    monkeypatch.setattr(send_message, "delay", boom)


def test_queue_text_broker_down_keeps_pending_and_does_not_raise(
        setup, graph_stub, monkeypatch, caplog, django_capture_on_commit_callbacks):
    _, _, conv = setup
    _broker_down(monkeypatch)
    with django_capture_on_commit_callbacks(execute=True):
        msg = outbound.queue_text(conv, "segredo do cliente")
    msg.refresh_from_db()
    assert msg.status == "pending"
    assert f"id={msg.id}" in caplog.text
    assert "ConnectionError" in caplog.text
    assert "amqp://" not in caplog.text
    assert "segredo" not in caplog.text


def test_flush_pending_broker_down_does_not_raise(tenants, graph_stub, monkeypatch,
                                                 django_capture_on_commit_callbacks):
    conn = make_connection(tenants[0])
    msg = outbound.queue_text(make_conversation(tenants[0]), "Oi")
    _broker_down(monkeypatch)
    with django_capture_on_commit_callbacks(execute=True):
        assert outbound.flush_pending(conn) == 1
    msg.refresh_from_db()
    assert msg.status == "pending"


def test_unreadable_token_fails_connection_and_keeps_message_pending(tenants, settings):
    settings.WHATSAPP_FAKE_GRAPH = True
    graph.FakeGraphClient.sent = []
    restaurant = tenants[0]
    User.objects.create_user(email="a@x.com", password="x", restaurant=restaurant,
                             role=User.Role.ADMIN, is_active=True)
    conn = make_connection(restaurant)
    WhatsAppConnection.objects.filter(pk=conn.pk).update(token_encrypted="chave-perdida")
    msg = outbound.queue_text(make_conversation(restaurant), "Oi")
    send_message(msg.id)
    conn.refresh_from_db()
    assert conn.status == "failed"
    assert conn.failure_reason == ("Não foi possível ler o token salvo. "
                                   "Peça a reconexão do número.")
    assert len(mail.outbox) == 1
    msg.refresh_from_db()
    assert msg.status == "pending"
    assert msg.attempts == 0
    assert graph.FakeGraphClient.sent == []
