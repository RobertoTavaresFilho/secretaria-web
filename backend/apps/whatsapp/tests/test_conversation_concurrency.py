"""Real races on PostgreSQL row locks. SQLite has no row locks, so these tests skip there."""
import threading
import time

import pytest
from django.db import connection, connections
from django.utils import timezone

from apps.whatsapp import graph
from apps.whatsapp.models import (
    Conversation,
    ConversationEvent,
    Customer,
    Message,
    WhatsAppConnection,
)
from apps.whatsapp.services import conversations as svc
from apps.whatsapp.services import outbound

S = Conversation.Status

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(connection.vendor != "postgresql", reason="requires PostgreSQL row locks"),
]


def run_racing(*targets):
    """Run each target in its own thread, released together by a barrier."""
    barrier = threading.Barrier(len(targets))
    results = [None] * len(targets)

    def runner(index, target):
        try:
            barrier.wait()
            results[index] = ("ok", target())
        except Exception as exc:  # noqa: BLE001 - the test inspects the outcome
            results[index] = ("error", exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=runner, args=(i, t)) for i, t in enumerate(targets)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads)
    return results


@pytest.fixture
def conv(tenants):
    customer = Customer.objects.create(restaurant=tenants[0], wa_id="5511999990001")
    return Conversation.objects.create(restaurant=tenants[0], customer=customer,
                                       status=S.WAITING_HUMAN, last_inbound_at=timezone.now())


def test_two_staff_assume_concurrently_only_one_wins(conv, people):
    for _ in range(3):
        Conversation.objects.filter(pk=conv.pk).update(
            status=S.WAITING_HUMAN, assigned_to=None, assigned_at=None)
        ConversationEvent.objects.filter(conversation=conv).delete()

        results = run_racing(lambda: svc.assume(conv.pk, people["attendant"]),
                             lambda: svc.assume(conv.pk, people["manager"]))

        winners = [value for kind, value in results if kind == "ok"]
        losers = [value for kind, value in results if kind == "error"]
        assert len(winners) == 1 and len(losers) == 1
        assert isinstance(losers[0], svc.ConversationConflict)
        assert losers[0].detail == "Outra pessoa já assumiu esta conversa."
        conv.refresh_from_db()
        assert conv.status == S.HUMAN
        assert conv.assigned_to_id == winners[0].assigned_to_id
        assert ConversationEvent.objects.filter(conversation=conv, kind="assigned").count() == 1


class BlockingClient:
    """Fake Graph client whose send waits on an Event, so the race window stays open."""

    release = threading.Event()
    entered = threading.Event()
    sent: list = []

    def send_text(self, to, body):
        BlockingClient.entered.set()
        BlockingClient.release.wait(timeout=5)
        BlockingClient.sent.append((to, body))
        return f"wamid.{len(BlockingClient.sent)}"

    def close(self):
        pass


@pytest.fixture
def blocking_graph(monkeypatch):
    BlockingClient.sent = []
    monkeypatch.setattr(graph, "get_graph_client", lambda connection: BlockingClient())
    return BlockingClient


def test_automation_send_vs_assume_concurrently_never_both(conv, people, blocking_graph):
    restaurant = conv.restaurant
    active = WhatsAppConnection(restaurant=restaurant, phone_number_id="111", waba_id="w",
                                display_phone="+55", status="active")
    active.set_token("tok")
    active.save()
    outcomes = set()

    for round_ in range(6):
        Conversation.objects.filter(pk=conv.pk).update(
            status=S.AUTOMATION, assigned_to=None, assigned_at=None,
            last_inbound_at=timezone.now())
        message = Message.objects.create(
            restaurant=restaurant, conversation=conv, direction="outbound", kind="text",
            text="Resposta automática", status="pending")
        blocking_graph.release.clear()
        blocking_graph.entered.clear()

        def release_later():
            # Give assume time to reach the conversation lock while send_text is blocked.
            blocking_graph.entered.wait(timeout=2)
            time.sleep(0.3)
            blocking_graph.release.set()

        releaser = threading.Thread(target=release_later)
        releaser.start()
        # Alternate a small head start so both orderings are exercised.
        assume_delay, deliver_delay = (0, 0.05) if round_ % 2 else (0.05, 0)

        def assume(delay=assume_delay):
            time.sleep(delay)
            return svc.assume(conv.pk, people["attendant"])

        def deliver(delay=deliver_delay, message_id=message.pk):
            time.sleep(delay)
            return outbound.deliver(message_id)

        results = run_racing(assume, deliver)
        blocking_graph.release.set()
        releaser.join(timeout=10)

        assert all(kind == "ok" for kind, _ in results), results
        message.refresh_from_db()
        conv.refresh_from_db()
        assert conv.status == S.HUMAN
        assert message.status in (Message.Status.SENT, Message.Status.CANCELLED)
        if message.status == Message.Status.SENT:
            # Sent, and only then assumed: never a send after the person took over.
            assert message.sent_at <= conv.assigned_at
        else:
            assert message.sent_at is None
        outcomes.add(message.status)

    assert outcomes == {Message.Status.SENT, Message.Status.CANCELLED}
