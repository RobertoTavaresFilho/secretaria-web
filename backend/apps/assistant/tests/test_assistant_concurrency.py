"""Races between the assistant and staff on PostgreSQL row locks (skipped on SQLite)."""
import threading
from types import SimpleNamespace

import pytest
from django.db import connection, connections, transaction
from django.utils import timezone

from apps.assistant import services
from apps.assistant.client import FakeAssistantClient
from apps.assistant.models import AssistantRun
from apps.assistant.tests.fakes import text_turn
from apps.whatsapp.models import Conversation, Customer, Message, WhatsAppConnection
from apps.whatsapp.services import conversations

S = Conversation.Status

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(connection.vendor != "postgresql", reason="requires PostgreSQL row locks"),
]


@pytest.fixture
def ctx(people, settings):
    settings.ASSISTANT_FAKE = True
    restaurant = people["admin"].restaurant
    WhatsAppConnection.objects.create(
        restaurant=restaurant, phone_number_id="PN1", waba_id="W", display_phone="5511",
        token_encrypted="x", assistant_enabled=True, status=WhatsAppConnection.Status.ACTIVE)
    customer = Customer.objects.create(restaurant=restaurant, wa_id="5511999990001")
    conversation = Conversation.objects.create(restaurant=restaurant, customer=customer,
                                               last_inbound_at=timezone.now())
    trigger = Message.objects.create(
        restaurant=restaurant, conversation=conversation, direction="inbound", kind="text",
        text="oi", status="received")
    return SimpleNamespace(conversation=conversation, trigger=trigger, people=people)


def run_in_thread(target, results, key):
    def runner():
        try:
            results[key] = ("ok", target())
        except Exception as exc:  # noqa: BLE001 - the test inspects the outcome
            results[key] = ("error", exc)
        finally:
            connections.close_all()

    thread = threading.Thread(target=runner)
    thread.start()
    return thread


def test_assume_during_model_call_drops_reply(ctx):
    entered, release = threading.Event(), threading.Event()

    def script(messages):
        entered.set()
        assert release.wait(timeout=10)
        return text_turn("Abrimos às 12h.")

    results = {}
    worker = run_in_thread(
        lambda: services.run_assistant(ctx.conversation.pk, ctx.trigger.pk,
                                       client=FakeAssistantClient(script)), results, "run")
    assert entered.wait(timeout=10)
    conversations.assume(ctx.conversation.pk, ctx.people["attendant"])
    release.set()
    worker.join(timeout=30)
    assert not worker.is_alive()

    kind, run = results["run"]
    assert kind == "ok", run
    assert run.outcome == AssistantRun.Outcome.SKIPPED
    assert not Message.objects.filter(conversation=ctx.conversation,
                                      direction="outbound").exists()
    ctx.conversation.refresh_from_db()
    assert ctx.conversation.status == S.HUMAN


def test_handoff_tool_loses_to_assume(ctx):
    locked, release = threading.Event(), threading.Event()
    results = {}

    def hold_lock_then_assume():
        with transaction.atomic():
            Conversation.objects.select_for_update().get(pk=ctx.conversation.pk)
            locked.set()
            assert release.wait(timeout=10)
            conversations.assume(ctx.conversation.pk, ctx.people["attendant"])

    holder = run_in_thread(hold_lock_then_assume, results, "assume")
    assert locked.wait(timeout=10)
    waiter = run_in_thread(
        lambda: conversations.hand_off(ctx.conversation.pk, "Pedido de reserva",
                                       "Vou passar seu pedido de reserva."),
        results, "handoff")
    waiter.join(timeout=1.5)
    assert waiter.is_alive(), "hand_off should block on the conversation row lock"
    release.set()
    holder.join(timeout=30)
    waiter.join(timeout=30)
    assert not holder.is_alive() and not waiter.is_alive()

    assert results["assume"][0] == "ok", results["assume"]
    assert results["handoff"] == ("ok", False)
    assert not Message.objects.filter(conversation=ctx.conversation,
                                      direction="outbound").exists()
    ctx.conversation.refresh_from_db()
    assert ctx.conversation.status == S.HUMAN
