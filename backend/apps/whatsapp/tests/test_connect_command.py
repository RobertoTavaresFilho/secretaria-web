import io

import pytest
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.audit.models import AuditEvent
from apps.identity.models import User
from apps.whatsapp import graph
from apps.whatsapp.graph import GraphError
from apps.whatsapp.models import Conversation, Customer, Message, WhatsAppConnection
from apps.whatsapp.services import connection as svc

TOKEN = "EAAB-secret"


class OkClient:
    def __init__(self, *a, **k):
        pass

    def get_phone_number(self):
        return {"id": "111"}


class BadClient(OkClient):
    def get_phone_number(self):
        raise GraphError(kind="credential", code=190, detail="Invalid OAuth token")


@pytest.fixture
def ok_graph(monkeypatch):
    monkeypatch.setattr(graph, "get_graph_client", lambda connection: OkClient())


def run_connect(slug="primeiro", pid="111", token=TOKEN, monkeypatch=None):
    if monkeypatch:
        monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", token)
    out = io.StringIO()
    call_command("connect_whatsapp", restaurant=slug, phone_number_id=pid, waba_id="w1",
                 display_phone="+55 11 99999-0000", stdout=out)
    return out.getvalue()


def test_connect_command_saves_connecting_and_encrypts_token(tenants, ok_graph, monkeypatch):
    out = run_connect(monkeypatch=monkeypatch)
    conn = WhatsAppConnection.objects.get(restaurant=tenants[0])
    assert conn.status == "connecting"
    assert TOKEN not in conn.token_encrypted
    assert conn.get_token() == TOKEN
    assert "Conexão salva como Conectando. Envie uma mensagem de qualquer celular para " \
           "+55 11 99999-0000 para ativar." in out
    assert TOKEN not in out
    event = AuditEvent.objects.get(action="whatsapp.connected")
    assert event.metadata == {"reconnect": False}
    assert event.actor is None


def test_connect_command_token_from_stdin(tenants, ok_graph, monkeypatch):
    monkeypatch.delenv("WHATSAPP_ACCESS_TOKEN", raising=False)
    monkeypatch.setattr("sys.stdin", io.StringIO(TOKEN + "\n"))
    call_command("connect_whatsapp", restaurant="primeiro", phone_number_id="111",
                 waba_id="w1", display_phone="x", token_stdin=True, stdout=io.StringIO())
    assert WhatsAppConnection.objects.get().get_token() == TOKEN


def test_connect_command_missing_token_or_slug(tenants, ok_graph, monkeypatch):
    monkeypatch.delenv("WHATSAPP_ACCESS_TOKEN", raising=False)
    with pytest.raises(CommandError):
        run_connect()
    with pytest.raises(CommandError):
        run_connect(slug="nope", monkeypatch=monkeypatch)


def test_connect_command_invalid_token_saves_nothing(tenants, monkeypatch):
    monkeypatch.setattr(graph, "get_graph_client", lambda connection: BadClient())
    with pytest.raises(CommandError, match="Token ou número inválido na Meta: Invalid OAuth"):
        run_connect(monkeypatch=monkeypatch)
    assert not WhatsAppConnection.objects.exists()
    assert not AuditEvent.objects.filter(action="whatsapp.connected").exists()


def test_reconnect_keeps_history_and_sets_connecting(tenants, ok_graph, monkeypatch):
    run_connect(monkeypatch=monkeypatch)
    conn = WhatsAppConnection.objects.get()
    svc.mark_active(conn)
    svc.mark_failed(conn, "token")
    customer = Customer.objects.create(restaurant=tenants[0], wa_id="5511")
    conv = Conversation.objects.create(restaurant=tenants[0], customer=customer)
    Message.objects.create(restaurant=tenants[0], conversation=conv, direction="inbound")
    run_connect(token="novo", monkeypatch=monkeypatch)
    conn.refresh_from_db()
    assert WhatsAppConnection.objects.count() == 1
    assert conn.status == "connecting"
    assert conn.failure_reason == ""
    assert conn.get_token() == "novo"
    assert Message.objects.count() == 1
    events = AuditEvent.objects.filter(action="whatsapp.connected").order_by("id")
    assert events.last().metadata == {"reconnect": True}


def test_phone_number_id_of_other_restaurant_rejected(tenants, ok_graph, monkeypatch):
    run_connect(monkeypatch=monkeypatch)
    with pytest.raises(CommandError, match="já está vinculado a outro restaurante"):
        run_connect(slug="segundo", monkeypatch=monkeypatch)
    assert WhatsAppConnection.objects.count() == 1
    assert WhatsAppConnection.objects.get().restaurant == tenants[0]


def make_conn(tenants, status="connecting"):
    conn = WhatsAppConnection(restaurant=tenants[0], phone_number_id="111", waba_id="w",
                              display_phone="x", status=status)
    conn.set_token(TOKEN)
    conn.save()
    return conn


def test_mark_active_only_from_connecting(tenants):
    conn = make_conn(tenants)
    assert svc.mark_active(conn) is True
    conn.refresh_from_db()
    assert conn.status == "active" and conn.activated_at is not None
    assert svc.mark_active(conn) is False
    failed = make_conn_failed(tenants)
    assert svc.mark_active(failed) is False
    failed.refresh_from_db()
    assert failed.status == "failed"


def make_conn_failed(tenants):
    WhatsAppConnection.objects.all().delete()
    return make_conn(tenants, status="failed")


def test_mark_failed_sends_one_email_per_transition(tenants):
    User.objects.create_user(email="adm@x.com", restaurant=tenants[0], role=User.Role.ADMIN,
                             is_active=True, password="pw-Forte-123")
    User.objects.create_user(email="att@x.com", restaurant=tenants[0], role=User.Role.ATTENDANT,
                             is_active=True, password="pw-Forte-123")
    conn = make_conn(tenants)
    assert svc.mark_failed(conn, "credential") is True
    assert svc.mark_failed(conn, "credential") is False
    assert len(mail.outbox) == 1
    msg = mail.outbox[0]
    assert msg.subject == "WhatsApp do restaurante com falha"
    assert msg.to == ["adm@x.com"]
    assert TOKEN not in msg.body
    event = AuditEvent.objects.get(action="whatsapp.connection_failed")
    assert event.metadata == {"reason": "credential"}
    conn.refresh_from_db()
    assert conn.status == "failed" and conn.failure_reason == "credential"


def test_disconnect_command(tenants):
    make_conn(tenants)
    call_command("disconnect_whatsapp", restaurant="primeiro", stdout=io.StringIO())
    assert WhatsAppConnection.objects.get().status == "disconnected"
    assert AuditEvent.objects.filter(action="whatsapp.disconnected").exists()
    with pytest.raises(CommandError):
        call_command("disconnect_whatsapp", restaurant="nope", stdout=io.StringIO())
