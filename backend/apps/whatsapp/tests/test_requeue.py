from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.whatsapp import tasks
from apps.whatsapp.models import Conversation, Customer, Message, WebhookEvent, WhatsAppConnection


def make_connection(restaurant, status, pnid):
    conn = WhatsAppConnection(restaurant=restaurant, phone_number_id=pnid, waba_id="W",
                              display_phone="+55", status=status)
    conn.set_token("tok")
    conn.save()
    return conn


def make_event(restaurant, key, status="received", minutes_ago=5, attempts=0):
    event = WebhookEvent.objects.create(event_key=key, restaurant=restaurant, payload={},
                                        status=status, attempts=attempts)
    WebhookEvent.objects.filter(pk=event.pk).update(
        received_at=timezone.now() - timedelta(minutes=minutes_ago))
    return event


def make_outbound(restaurant, wa_id, status="pending", minutes_ago=5, direction="outbound",
                  attempts=0):
    customer = Customer.objects.create(restaurant=restaurant, wa_id=wa_id)
    conv = Conversation.objects.create(restaurant=restaurant, customer=customer)
    msg = Message.objects.create(restaurant=restaurant, conversation=conv, direction=direction,
                                 text="x", status=status, attempts=attempts)
    Message.objects.filter(pk=msg.pk).update(
        created_at=timezone.now() - timedelta(minutes=minutes_ago))
    return msg


def test_requeue_stale_picks_old_received_events_and_pending_messages(tenants, monkeypatch):
    active, other = tenants
    make_connection(active, "active", "P1")
    make_connection(other, "failed", "P2")

    old_event = make_event(active, "msg:old")
    make_event(active, "msg:fresh", minutes_ago=0)
    make_event(active, "msg:done", status="processed")
    make_event(active, "msg:failed", status="failed")
    make_event(None, "msg:ignored", status="ignored")
    make_event(active, "msg:retrying", attempts=1)          # retry chain already running

    old_msg = make_outbound(active, "551")
    make_outbound(active, "552", minutes_ago=0)              # too recent
    make_outbound(active, "553", status="sent")              # not pending
    make_outbound(active, "554", direction="inbound", status="received")
    make_outbound(other, "555")                              # connection not active
    make_outbound(active, "556", attempts=2)                 # retry chain already running

    events, messages = [], []
    monkeypatch.setattr(tasks.process_webhook_event, "delay", events.append)
    monkeypatch.setattr(tasks.send_message, "delay", messages.append)

    assert tasks.requeue_stale() == {"events": 1, "messages": 1}
    assert events == [old_event.id]
    assert messages == [old_msg.id]


def test_requeue_stale_reprocesses_event_whose_dispatch_was_lost(tenants):
    restaurant = tenants[0]
    make_connection(restaurant, "active", "PNID1")
    event = WebhookEvent.objects.create(
        event_key="status:wamid.Z:delivered", restaurant=restaurant, phone_number_id="PNID1",
        payload={"status": {"id": "wamid.Z", "status": "delivered"}})
    WebhookEvent.objects.filter(pk=event.pk).update(
        received_at=timezone.now() - timedelta(minutes=3))
    tasks.requeue_stale()  # eager in tests: the task runs inline
    event.refresh_from_db()
    assert event.status == "processed"


def test_beat_runs_requeue_stale_every_60_seconds():
    entries = [e for e in settings.CELERY_BEAT_SCHEDULE.values()
               if e["task"] == "apps.whatsapp.tasks.requeue_stale"]
    assert len(entries) == 1
    assert entries[0]["schedule"] == 60.0
    assert tasks.requeue_stale.name == "apps.whatsapp.tasks.requeue_stale"
